# Security

## Reporting a vulnerability

Report a vulnerability privately through GitHub Security Advisories:

https://github.com/Priahi/eo-provenance/security/advisories/new

Include the version, the command you ran, and what you expected. Do not open a public issue for an unfixed vulnerability.

## What this project does

`eo-provenance` builds manifests and checks licence labels on files you already have. It does not authenticate users and it does not store data.

`eoprov weights verify-links` requests the URLs recorded in a register. Point it only at URLs you trust. Pass `--map` when you want the check to make no network calls.

A manifest stores tile paths and SHA-256 digests. Treat a manifest as data about your training set. Do not publish one if those paths are sensitive.

A passing check is an engineering result. It is not a statement that a dataset or a set of weights is safe to ship, and it is not legal advice.

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes |
