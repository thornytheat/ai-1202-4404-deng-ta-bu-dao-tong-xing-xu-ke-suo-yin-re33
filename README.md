> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 灯塔步道通行许可索引

海岸巡护员提交灯塔步道通行时段许可，服务返回撤单回滚后仍安全开放的步道入口。每条建议带有效版本、检索来源和观测状态。入口风级承载和小组人数同时满足。

## 本地运行

```sh
export PYTHONPATH=src
python3 -m beaconpermit demo
python3 -m beaconpermit demo --dirty
python3 -m unittest
pytest -q
```

`demo --dirty` 使用独立的临时库，先查询登记册，再签发含错误行的增量、变更限制与观测值，最后展示变化前后的结果与拒绝原因。

## 查询与发布

```sh
python3 -m beaconpermit seed
python3 -m beaconpermit permit '栈道通行' --request-id local-example
python3 -m beaconpermit versions
python3 -m beaconpermit serve --seed
```

`--input` 可以读取由 `working_register.json` 的 `query` 对象另存的请求。`load` 接收登记、签发、恢复、词典、限制和观测 JSON。

## 通行单

```sh
python3 -m beaconpermit pass '栈道通行' --pass-id team-7 --party 13 --valid-for 900
python3 -m beaconpermit pass-event event.json
python3 -m beaconpermit pass-status team-7
```

`pass` 从检索结果签出通行单：强风时只承诺背风且有余位的入口，单口装不下时按推荐顺序合并承诺范围，回执的 `redeemable_at` 写明可核销入口。同一 `--pass-id` 重试不重复扣名额。`pass-event` 记录撤单、核销、离场（JSON 含 `event_id, pass_id, kind`），撤单或离场后余位可再派，迟到核销不恢复原单。

## Compose

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:18203/healthz
curl -fsS http://127.0.0.1:18203/routes
docker compose exec app python3 -m beaconpermit demo --dirty
docker compose exec app python3 -m unittest
docker compose down
```

使用 `POST /api/permit` 提交查询，`GET /api/permit/receipt?request_id=…` 回读判断，`POST /api/permit/feedback` 记反馈。变更接口需要 `SEARCH_OPERATOR_KEY`。通过 `SEARCH_READER_KEYS` 配置可读取授权条目的身份。两项均由环境注入。查询与管理的字段字典见 [接口与运行数据](docs/SPEC.md)。
