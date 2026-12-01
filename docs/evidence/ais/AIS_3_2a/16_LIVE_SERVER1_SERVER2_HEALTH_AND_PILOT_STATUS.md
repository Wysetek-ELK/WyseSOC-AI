# 16 — Live Server 1 & Server 2 Health & Pilot Status

Probed `http://172.26.41.240/api/health` post-deploy: `status=healthy`, DB `postgresql`, `local_llm` `Qwen/Qwen3-14B-AWQ` (`ONLINE`). Server 1 is `DEPLOYED_AND_VERIFIED` at `82c06ab8b45f0fa91aed951dff1539e5f3f1f31a`. Live 5-incident pilot & 20-incident benchmark (`AIS_2_6E_FROZEN_20`) remain `NOT_VERIFIED` because Admin HTTP credentials for `/api/ais32/runs` are not stored in the repository. Server 2 was not modified or restarted.
