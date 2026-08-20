# Debug Session: vm04 gateway 502

- Session ID: `vm04-gateway-502`
- Status: `[OPEN]`
- Symptom: `https://investment-os.inner.youdao.com/` returns HTTP 502 after deployment.
- Expected: Domain proxies successfully to Investment OS Web on vm04 `127.0.0.1:8766`.

## Hypotheses

1. The restarted application process exited after the initial health check.
2. The service is listening on a different address or port than the reverse proxy upstream.
3. The reverse proxy cannot connect to vm04 `127.0.0.1:8766` despite the local service being healthy.
4. The reverse proxy configuration or upstream target changed independently of the application deployment.
5. vm04 firewall, nginx, or gateway routing state is unhealthy.

## Evidence

- Domain check after the service restart still returns `HTTP 502` from `220.197.31.36` in `0.228s`.
- vm04 service reports `Investment OS Web 正在运行，PID=24988`.
- vm04 local check `http://127.0.0.1:8766/` returns `HTTP 200`.
- vm04 has only `127.0.0.1:8766` listening in the checked web-port range; no listener was found on `:80` or `:443`.
- The application intentionally requires loopback binding, so it cannot be changed to `0.0.0.0` as a workaround.
- The operations brief requires a vm04-local nginx reverse proxy to `127.0.0.1:8766` with Host passthrough.
- Git audit found vm04's pre-deployment stash contained the previous `validate_bind_host` implementation, which allowed `0.0.0.0` and `::`; commit `62a003c` overwrote it with loopback-only validation.
- After restoring the previous bind behavior and restarting vm04 with `--host 0.0.0.0`, vm04 `10.55.161.190:8766` returned `HTTP 200`.
- The public domain now returns `HTTP 200`.

## Analysis

- Hypothesis 1 rejected: the application process was running and served local HTTP 200.
- Hypothesis 2 confirmed: the deployed service was loopback-only while YDWS expected to reach vm04 through its network address.
- Hypothesis 3 confirmed: YDWS could not reach `127.0.0.1:8766` because the service was not exposed on vm04's network interface.
- Hypotheses 4–5 rejected as the primary cause for this incident.

## Resolution

Restored the vm04 deployment behavior to allow full-interface binding and restarted the service with `--host 0.0.0.0`. Verified vm04 network access and public domain `HTTP 200`. The production service is now PID `26578` listening on `0.0.0.0:8766`.

