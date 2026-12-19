# Build a lab you can leave unattended

Describe a small change on a laptop, close the lid and come back to a checked pull request or a clear question. Start with one computer that can stay awake.

**Keep three responsibilities separate.** Limen owns claims, execution, review and publication. Homelab prepares the computer and checks the assumptions a service makes about it. The project states what success means, including the check a fresh reviewer should be able to run. Installing the host modules is neither a prerequisite for using Limen nor a grant of repository access.

**Prove the handoff.** A green system build says nothing about credentials, model availability or the tools visible in a sandbox. Give the builder and reviewer separate writable workspaces, the same ordinary tools and only the grants each needs. They share a revision, not a mutable checkout. Require a human merge for the trial so mistakes are easy to inspect.

**Keep failures local.** A missing optional tool should not block unrelated work. If the machine needs maintenance, prevent new claims and preserve unfinished work before taking the worker down. Never infer that it is idle from a missing signal.

**Keep the example replaceable.** Modules and instructions can travel. Inventory, access decisions, credentials and run records stay with the operator. Test the design by following the [home worker trial](docs/home-worker.md) from a clean checkout, then repeating it after a dependency changes. Count interventions and lost work, not just running processes.
