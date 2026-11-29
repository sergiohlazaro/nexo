"""Encryption at rest (ADR 0017): one data key per installation, wrapped with each user's
password (Argon2id) and with a recovery key; SQLCipher for workspace databases and
AES-256-GCM streams for originals, backups and exports."""
