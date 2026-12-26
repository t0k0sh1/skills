# Lens: Security

Find paths where an attacker controls something they should not, or learns something they should not.

## Method

1. List the sources of untrusted data in scope: request parameters, headers, cookies, bodies, file uploads, message queues, webhooks, files and archives read from outside, environment variables set by others, command-line arguments of privileged tools, deserialized data, and responses from third-party services.
2. List the sinks: SQL and other query languages, shell and subprocess calls, file paths, HTML and template output, URLs fetched by the server, redirects, deserializers, XML parsers, `eval` and dynamic imports, regexes built at runtime, log output, and response bodies.
3. Trace each source to every sink it reaches, across function and module boundaries. At each step, note what validation, encoding, or parameterization happens and whether it fits the sink (HTML escaping does not protect SQL; a deny list rarely protects a path). For file paths, also check for a gap between checking a file and using it, predictable temporary files, and archive entries that escape the target directory.
4. For each entry point, check who may call it: authentication, authorization on the specific object (not only on the route), tenant isolation, and CSRF protection for state-changing requests. Check that a request cannot set fields its caller may not change (mass assignment), and that raised privileges are dropped after use.
5. Check secrets and crypto: hard-coded credentials, secrets in logs or error messages, weak or custom algorithms, predictable randomness for tokens, missing signature or MAC checks, non-constant-time comparison of secrets, and disabled TLS verification.
6. Check dependencies only where the code in scope calls a known-vulnerable or unsafe API of them; do not list advisories for unused code.

## Not a finding

A sink reached only by data the program itself controls, or a missing hardening header with no concrete exploit path. Report a trust assumption as plausible and name it, rather than as confirmed.
