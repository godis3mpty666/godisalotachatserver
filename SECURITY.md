# Security

**Never post passwords, tokens, cookies, overlay links or files from `data/` in an issue.**

Please report security problems privately: open the *Security* tab of this repository and choose *Report a vulnerability*. If that button is missing, open an issue that only says you found a security problem, without details.

If a token became public, revoke it at the platform first (Twitch, YouTube, Kick, Spotify, OpenAI) and then connect again in the dashboard.

## How access works

- The first sign-in uses a one-time password or link: one use, valid for 24 hours at most.
- Passwords are stored as scrypt hashes, session cookies only as hashes.
- Five failed sign-ins lock an address for 15 minutes.
- Platform tokens are stored unencrypted in `/opt/godisalotachat/data`, readable only by the service user and root.
- Overlay links work without signing in. Whoever has one can view and change your overlay pages.
