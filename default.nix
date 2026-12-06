# Alfredo's definition for hermes-agent. See ./README.md.
{ pkgs, lib, facts, fin }:
let
  inherit (facts) vaultRoot recipesRoot;

  tools = import ./tools { inherit pkgs lib facts fin; };
  inherit (tools) meals drafts agenda budget documents;

  # The only skills offered besides the essential `hermes-agent`.
  skills = pkgs.linkFarm "alfredo-skills" {
    meal-planning = ./skills/meal-planning;
    recipe-new = ./skills/recipe-new;
    recipe-import = ./skills/recipe-import;
    recipe-aisle = ./skills/recipe-aisle;
    agenda = ./skills/agenda;
    budget = ./skills/budget;
    documents = ./skills/documents;
  };

  mcpServers = {
    meals = { command = lib.getExe meals; args = [ "serve" ]; };
    agenda = { command = lib.getExe agenda; args = [ "serve" ]; };
    budget = { command = lib.getExe budget; args = [ "serve" ]; };
    documents = { command = lib.getExe documents; args = [ "serve" ]; };
    # The model and the downloads get 600s each, above hermes' default 300s per call.
    drafts = { command = lib.getExe drafts; args = [ "serve" ]; timeout = 660; };

    # Read-only: recipes reach the library through `promote_draft` and the cookidoo sync. Search is meals'
    # find_recipes, which knows aisle.conf's food names (cook's needs every word exactly, accents included).
    cook = {
      command = lib.getExe (pkgs.callPackage ./packages/cook-mcp.nix { });
      env.COOK_RECIPES_DIR = "${recipesRoot}/library";
      tools.include = [ "read_recipe" ];
    };
    fetch.command = lib.getExe pkgs.mcp-server-fetch;
    time.command = lib.getExe pkgs.mcp-server-time;

    # Fetched at service start: https://github.com/bphenriques/agents-alfredo/issues/1
    vault = {
      command = "${pkgs.nodejs}/bin/npx";
      args = [ "-y" "@bitbonsai/mcpvault@0.16.0" vaultRoot ];
      tools.include = [
        "search_notes" "read_note" "read_multiple_notes" "write_note" "patch_note" "move_note" "list_directory"
        "get_frontmatter" "update_frontmatter" "manage_tags"
      ];
    };
  };
in
{
  inherit (tools) cookidoo meals drafts agenda budget documents;

  soul = builtins.readFile ./persona/SOUL.md;
  workspace = builtins.replaceStrings [ "@vaultRoot@" ] [ vaultRoot ] (builtins.readFile ./persona/workspace.md);

  # For mcpvault's `#!/usr/bin/env node`.
  packages = [ pkgs.nodejs ];

  inherit mcpServers;

  settings = {
    # "auto" hides MCP tools behind a search indirection, and the model then drops their required arguments.
    tools.tool_search.enabled = "off";

    # A turn takes at most 12 model calls in practice, and a model retrying a failing tool would otherwise loop unbounded.
    # Warned at 80%, it answers rather than being cut off.
    agent = {
      max_turns = 25;
      budget_warning_ratio = 0.8;
      # "auto" briefs `acp`, `cli` and `tui` as a coding agent in a project (the workspace's AGENTS.md).
      coding_context = "off";
      # Appended to its prompt over ACP, whose one client is the desktop menu (quick-key's Ask).
      platform_hints.acp = "You answer in the user's desktop menu, in a small box: keep answers short.";
    };

    # Otherwise hermes adds four prompt/resource wrapper tools per server, outside the allowlists.
    mcp_servers = lib.mapAttrs (_: _: { tools = { resources = false; prompts = false; }; }) mcpServers;

    # No `search`: queries leave for a third-party engine and its results are untrusted text. Pages go through `fetch`.
    # No `todo`: a model takes its list for the user's tasks, which are the agenda's.
    # No `terminal` or `cronjob`: what the model reads can steer it, so it gets only these and the MCP servers.
    # Every platform gets the same set, so a conversation moved keeps it. Unset, `acp` falls back to hermes' coding set
    # and `cron` (jobs the owner schedules) to its full core set.
    platform_toolsets = lib.genAttrs [ "api_server" "cli" "acp" "cron" ] (_: [ "memory" "session_search" "vision" "skills" ]);

    skills = {
      # Read-only, so agent-created skills land in HERMES_HOME/skills.
      external_dirs = [ "${skills}" ];
      # The local model misjudges what it learned, so its skill writes wait for `/skills approve`.
      write_approval = true;
    };
  };
}
