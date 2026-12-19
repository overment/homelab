# What crosses the public boundary

This is a **one-way snapshot**, not a mirror. I choose a single revision of my private setup. An allowlist names each source file, its destination here and its expected permissions. There are no directory wildcards. Adding a file beside a shared module doesn't publish it. A few setups have separate public versions so you get examples instead of my links, machine choices or application settings.

The exporter reads tracked files from that revision, rejects unexpected types and modes, scans names and content for known private markers and checks the resulting flake. The first public snapshot has no parent. Later snapshots can name a previous public commit. None inherits the source repository's history, remotes or working files. The snapshot commit records a source revision for traceability. Exporting isn't publishing. A clean scan is only a backstop; someone still needs to read the candidate, inspect images and review the dependencies and instructions.

**Optional examples:** [speech and search tools](local-ai.md) include source, dependency pins and offline tests, not recordings, model weights, accounts or running services. [Extras](extras.md) include disabled host modules, a static viewer and synthetic dashboard templates, not a collector, ingress, hosting configuration or exported traces. Some clients make network requests when you run them. Check the destination first.

**What stays behind:** real hosts and logins, network names and addresses, machine and project lists, bookmarks, live worker settings and grants, keys, encrypted files and recipients, deployment automation, job records, private guides and history. The canary and its repository and model are examples. They grant no access.

**When adapting it:** keep an untouched snapshot for comparison. Compose the modules from a separate private configuration, keep plaintext credentials outside flake sources and review every grant. Store reports and customized desktop files privately. A change here doesn't flow back into a running lab, and a new snapshot won't update your Mac automatically.
