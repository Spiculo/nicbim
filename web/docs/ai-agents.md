---
description: Use the Assistant panel or connect Claude, opencode or another MCP client, and review every change before it reaches your model.
section: Automate
order: 600
---

# Assistant and AI agents

An AI agent can read the project, take pictures of it and change it. By default, its changes go into a
separate design option. You review them before they reach your model.

AI is optional. It uses your own provider and key.

## The Assistant panel

1. Open *Edit › Preferences… › Assistant*.
2. Choose *Anthropic*, or *OpenAI-compatible* for other services and local models. Type the model name. For
   an OpenAI-compatible service, type its base URL.
3. Type the API key. NicBim stores it in the credential store of the operating system.
4. Open *View › Panels › Assistant* and write what you need.

For example: *Make every window on Level 2 50 cm wider.*

The panel sends your message, the current selection and view, and a summary of the project to the provider
that you chose. The agent can request more data from the model.

Conversations are kept in a list. You can rename, fork, archive and delete them.

## Studio agents

A studio agent works for a long time on one brief, for example a complete house with its sheets. You can work in the
same model at the same time.

1. Open *View › Panels › Studio*.
2. Write what to design, where and for whom. Press *Start*.
3. Send messages while it works. *As a small task* gives the message to a helper, and the agent continues its plan.
4. Answer its questions in the same box. *Pause* and *Stop* act on the selected agent. *Restart* continues a stopped
   agent from its plan and notes.

It uses the provider, the model and the key of the Assistant. A long session can cost much more than a short question.

The project setting `agent_changes` decides where its work goes. With `option`, all of it goes into one design option.
With `agent_decides`, it works in the model that you have open.

The same agents work from the command line:

```bash
pixi run kimbim --project my-house studio start "A two-storey house with a patio" --title "Patio house"
pixi run kimbim --project my-house studio list
```

## Connect another agent

NicBim works with programs that support MCP, and with agents that run commands.

```bash
pixi run kimbim setup claude-desktop
pixi run kimbim setup claude-code --project my-house
pixi run kimbim setup opencode --project my-house
```

Each command adds NicBim to the agent's configuration and keeps your other settings. Restart the agent
after it. `--print` shows the configuration and writes nothing.

*Help › Connect an AI agent…* shows the same configuration to copy.

For another MCP client, use this server command:

```bash
pixi run kimbim mcp --project my-house
```

Agents work on the project while it is open in NicBim, and also when the app is closed. When it is open,
the status bar shows *Agent: live*. *Disconnect* stops access to that window.

## Review a proposal

Each task of an agent makes a design option named `agent/<task>`. When the task is finished, a bar appears
above the status bar.

| Button | What it does |
|---|---|
| Review | Lists the added, modified and removed elements, field by field. *Show in 3D* selects them |
| Accept | Combines the option into yours and saves a version |
| Reject | Deletes the option. Your model does not change |

If you and the agent changed the same value, choose which one to keep before you accept.

If your project has unsaved changes when a task starts, NicBim first saves them as a version.

Agents cannot accept, combine or delete options.

## Permissions

Two project settings control agents. Agents can read them but cannot change them.

| Setting | Values | Default |
|---|---|---|
| `agent_changes` | `option`: changes wait for your review. `direct`: changes go into your model. `agent_decides`: the agent chooses for each task | `option` |
| `agent_scripts` | `true` lets agents run Python scripts on the project | `false` |

Change them in the [Python console](scripting.md#python-console), then save the project:

```python
import kimbim.settings
kimbim.settings.set_project_settings('{"agent_changes": "option", "agent_scripts": false}')
```

Turn on `agent_scripts` only for agents that you trust. A script can do anything that you can do on your
computer.

Agents can also change your keyboard shortcuts and app preferences when you ask. NicBim shows the old and the
new values, and changes nothing until you accept.

## What agents can do

The [Command reference](command-reference.md) lists every operation.
