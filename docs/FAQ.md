# Frequently asked questions

## What is corral?

Corral is a tmux sidebar for coding-agent sessions. It brings session status, recovery, and daily spend into one window so you can see which agents are running, waiting, or finished without checking every pane.

## Do I need tmux?

Yes. Corral is built around tmux sessions, so install tmux first and follow the README for the current installation steps for your platform.

## Which coding agents does it work with?

Check the README for the current list of supported agents and any setup each one needs. If an agent is not listed, open an issue with the agent name, version, and how it exposes session status.

## Why is a session missing or showing the wrong status?

Confirm that the agent is running inside tmux, that corral can see the tmux server, and that you are looking at the right session. Note your operating system, tmux version, corral version, and the exact status shown. Remove tokens, prompts, and private code before posting logs.

## How is daily spend calculated?

Spend is an estimate based on the usage information available from the supported agents. Treat it as a guide for spotting expensive sessions, and check your provider account for the authoritative bill.

## How do I report a security problem?

Follow `SECURITY.md` instead of opening a public issue with credentials or exploit details.

## How can I contribute?

Read `CONTRIBUTING.md`, keep changes focused, and run the relevant tests. Explain how you tested the change in the pull request.
