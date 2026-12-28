## Summary

<!-- Briefly describe what changed and why. -->

## Type of Change

- [ ] Bug fix
- [ ] New feature / enhancement
- [ ] Documentation / CI / packaging
- [ ] Security hardening

## Verification Checklist

- [ ] `cd web; npm run typecheck; npm run build; npm run verify` passes
- [ ] `python -W error::ResourceWarning -m unittest discover -s tests -v` passes
- [ ] No console windows flash on Windows (`cmd.exe` / `powershell.exe` / `clip.exe` avoided)
- [ ] No personal paths, usernames, LAN IPs, or secrets introduced
- [ ] UTF-8 without BOM + LF line endings preserved
