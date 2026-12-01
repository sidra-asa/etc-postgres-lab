# ETC PostgreSQL Lab

國道車流量與交通壅塞分析及 PostgreSQL 查詢最佳化實驗環境

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%7C%2017-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Status-Baseline%20Ready-brightgreen)

## 專案簡介

本專案為資料庫課程作業，以交通部高速公路局公開的 ETC 交通資料（Traffic Data Collection System, TDCS）建立國道交通分析的迷你世界（Mini-world），探討上游門架通行量與相鄰路段平均車速的關係，並比較 PostgreSQL 的查詢最佳化策略。

目前已完成一天的真實資料下載、ETL、資料庫建置、基準查詢測試及 GHCR 跨平台映像發布。組員可以直接連線學校既有的 PostgreSQL 資料庫，或使用 Docker 建立獨立且可重現的實驗環境。

> [!NOTE]
> 目前為 **v1.0.0 — Baseline Environment Ready** 階段。資料與基準查詢已可使用；各項最佳化策略的正式效能比較、結果截圖及課程報告尚待完成。GHCR 發布依維護者回報完成，AMD64 映像的實際運行測試尚待確認。

## 目錄

- [專案目標](#專案目標)
- [資料來源與規模](#資料來源與規模)
- [資料庫綱目](#資料庫綱目)
- [系統架構](#系統架構)
- [快速開始](#快速開始)
- [基準查詢](#基準查詢)
- [查詢最佳化實驗](#查詢最佳化實驗)
- [初步測試結果](#初步測試結果)
- [從原始碼建置](#從原始碼建置)
- [維護者發布流程](#維護者發布流程)
- [重設實驗環境](#重設實驗環境)
- [常見問題](#常見問題)
- [資料授權與引用](#資料授權與引用)

## 專案目標

| 課程作業要求 | 目前實作 | 狀態 |
| --- | --- | --- |
| 使用網路公開資料 | 高公局 TDCS M03A、M05A | 已完成 |
| 至少兩張資料表 | `m03a`、`m05a` | 已完成 |
| 至少一張表超過 100,000 筆 | 488,160 筆與 642,240 筆 | 已完成 |
| 匯入 PostgreSQL | Docker 與學校 PostgreSQL | 已完成 |
| 至少三個使用大型表的查詢 | 選擇性查詢、大型表 JOIN、彙總排行 | 基準查詢已執行 |
| 比較多種最佳化策略 | 索引、JOIN 演算法、查詢改寫等 | 待實驗 |
| 報告、畫面、時間與結論 | 執行計畫、效能數據及分析 | 待完成 |

交通分析是應用情境，**查詢最佳化（Query Optimization）才是本作業的核心**。本專案不以預測壅塞或證明車流量與車速的因果關係為目標。

## 資料來源與規模

| 資料集 | 內容 | 統計粒度 | 官方來源 |
| --- | --- | --- | --- |
| M03A | 各類車種通行量統計 | 每五分鐘、單一門架、車種 | [歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/) |
| M05A | 站間各車種平均行駛車速 | 每五分鐘、相鄰門架路段、車種 | [歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M05A/) |

### v1.0.0 實驗資料

| 資料表 | 實際筆數 | 起始時間 | 結束時間 |
| --- | ---: | --- | --- |
| `public.m03a` | 488,160 | 2025-11-03 00:00:00 | 2025-11-03 23:55:00 |
| `public.m05a` | 642,240 | 2025-11-03 00:00:00 | 2025-11-03 23:55:00 |
| **合計** | **1,130,400** | | |

資料來自 2025-11-03 的官方每日壓縮檔，每個資料集包含 288 個五分鐘 CSV。ETL 驗證檔名、時間、欄位格式及筆數，並產生 SHA-256 雜湊值紀錄；未使用合成資料。

本機 Docker 與學校資料庫的筆數及時間範圍均已確認一致，尚未進行跨環境逐筆內容比對。資料集版本及雜湊值以映像內 `/opt/etc-data/manifest.json` 為準。

### 資料品質與分析限制

- 本機驗證時，M03A 負數通行量為 0 筆。
- M05A 中 `volume <= 0` 與 `mean_speed IS NULL OR mean_speed <= 0` 各有 166,051 筆；兩個計數相同不代表已證明是完全相同的資料列。
- 保留原始紀錄，Q2、Q3 僅使用 `volume > 0` 且 `mean_speed > 0` 的 M05A 紀錄。
- 低速門檻 60 km/h 為本作業操作性定義，不是官方壅塞標準。
- 同一車輛可能通過多座門架，門架通行量加總不等於不重複車輛數。

## 資料庫綱目

### `public.m03a` — 門架車流量

| 欄位 | PostgreSQL 型態 | Nullable | 說明 |
| --- | --- | --- | --- |
| `time_interval` | `timestamp without time zone` | No | 五分鐘統計時階 |
| `gantry_id` | `text` | No | ETC 門架編號 |
| `direction` | `text` | No | 行車方向 |
| `vehicle_type` | `smallint` | No | 車種代碼 |
| `volume` | `integer` | No | 門架通行車輛數 |

候選鍵：`(time_interval, gantry_id, vehicle_type)`。

### `public.m05a` — 路段車速

| 欄位 | PostgreSQL 型態 | Nullable | 說明 |
| --- | --- | --- | --- |
| `time_interval` | `timestamp without time zone` | No | 五分鐘統計時階 |
| `gantry_from` | `text` | No | 上游門架編號 |
| `gantry_to` | `text` | No | 下游門架編號 |
| `vehicle_type` | `smallint` | No | 車種代碼 |
| `mean_speed` | `numeric` | Yes | 路段平均車速（km/h） |
| `volume` | `integer` | No | 路段統計車輛數 |

候選鍵：`(time_interval, gantry_from, gantry_to, vehicle_type)`。

### 概念關聯

```mermaid
flowchart LR
    V["M03A：門架車流量"] --- K["相同時階、上游門架、車種"]
    K --- S["M05A：相鄰路段車速"]
```

```sql
ON v.time_interval = s.time_interval
AND v.gantry_id = s.gantry_from
AND v.vehicle_type = s.vehicle_type
```

M03A 與 M05A 的空間粒度不同，JOIN 表示同時階、同車種的上游門架通行量與相鄰路段車速之關聯，並不保證來自同一批車輛。此關聯未建立外鍵約束。

Baseline 刻意不建立主鍵索引、外鍵及實驗索引，以便比較不同存取路徑。候選鍵唯一性由本機初始化驗證腳本檢查；這不是正式營運資料庫的設計建議。

## 系統架構

```mermaid
flowchart TD
    A["高公局 TDCS：每日 tar.gz"] --> B["Python ETL：下載、驗證、正規化、合併"]
    B --> C["Gzip CSV + Manifest"]
    C --> D["Docker PostgreSQL 17"]
    D --> E["GHCR：amd64 / arm64"]
    D -->|"psql client-side COPY"| F["學校 PostgreSQL 16 / project_3"]
    E --> G["組員本機 Docker：獨立實驗"]
    F --> H["組員 SQL Client：共用查詢"]
```

| 項目 | 學校 PostgreSQL | 本機 Docker / GHCR |
| --- | --- | --- |
| PostgreSQL | 16.4 | 本機已驗證 17.12 |
| Database | `project_3` | `etc_lab` |
| Schema | `public` | `public` |
| 資料集 | 相同日期、相同筆數 | 相同日期、相同筆數 |
| 用途 | 共用資料與查詢 | 獨立索引、參數及查詢改寫實驗 |
| 組員需安裝 Docker | 否 | 是 |
| 實驗隔離 | 共用表，需協調 | 各自 Volume |

### 專案結構

```text
etc-postgres-lab/
├── Dockerfile
├── compose.yaml
├── .dockerignore
├── .gitignore
├── README.md
├── raw/                         # 每日 tar.gz 快取，ETL 產生
├── data/                        # ETL 產生，不提交 Git
│   ├── m03a.csv.gz
│   ├── m05a.csv.gz
│   └── manifest.json
├── init/
│   ├── 01-schema.sql
│   └── 02-import.sh
├── scripts/
│   └── prepare_data.py
└── sql/
    ├── 00-validate.sql
    ├── 01-baseline.sql
    └── 02-index-examples.sql
```

## 快速開始

組員可從下列兩種方式擇一，不需要重新下載原始交通資料。

### 方式 A：學校 PostgreSQL（最快開始）

適合僅需查詢資料、理解資料結構及測試 SQL 的組員。安裝 [DBeaver Community](https://dbeaver.io/download/) 或使用其他 PostgreSQL Client。

| 連線欄位 | 設定 |
| --- | --- |
| DBMS | PostgreSQL |
| Host / Port | 由組內私下提供 |
| Database | `project_3` |
| Username / Password | 使用學校授權的帳號，私下取得 |
| Schema | `public` |
| TLS / VPN | 依學校連線規定設定 |

連線後執行下列唯讀查詢確認環境：

```sql
SELECT current_database(), current_user, version();

SELECT 'm03a' AS dataset, COUNT(*) AS rows,
       MIN(time_interval) AS start_time, MAX(time_interval) AS end_time
FROM public.m03a
UNION ALL
SELECT 'm05a', COUNT(*), MIN(time_interval), MAX(time_interval)
FROM public.m05a;
```

預期兩表分別為 488,160 與 642,240 筆。學校資料已匯入且完成 `VACUUM (ANALYZE)`，組員不必建表或重新匯入。

> [!CAUTION]
> `project_3` 還有其他既有系統資料表。本作業僅操作 `public.m03a` 與 `public.m05a`，不得清空資料庫、刪除 `public` Schema、修改其他系統資料表或調整伺服器全域設定。索引及物化檢視等 DDL 請先在組內協調；建議移至獨立 Docker 環境進行，避免互相干擾。

### 方式 B：GHCR Docker（獨立實驗推薦）

#### 1. 安裝 Docker

| 平台 | 安裝方式 | Linux Container 架構 |
| --- | --- | --- |
| Windows Intel / AMD | [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)（WSL 2 / Linux containers） | `linux/amd64` |
| Windows ARM | Docker Desktop（須符合支援條件） | `linux/arm64` |
| macOS Intel | [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) | `linux/amd64` |
| macOS Apple Silicon | Docker Desktop 或 OrbStack | `linux/arm64` |
| Linux | Docker Engine + Compose | `linux/amd64` 或 `linux/arm64` |

下載或 clone 本 Repository，進入包含 `compose.yaml` 的目錄。以下指令均可單行執行，避免 PowerShell 與 macOS/Linux shell 的換行語法差異。

#### 2. 設定 GHCR 映像

將本機 `compose.yaml` 的 `services.db.image` 由 `etc-postgres-lab:1.0` 改成以下值，其餘設定維持不變：

```yaml
image: ghcr.io/GITHUB_OWNER/etc-postgres-lab:1.0.0
```

**請先將 `GITHUB_OWNER` 替換成實際 GitHub Package 擁有者的小寫名稱**（帳號或組織）。也可從 Repository 的 Packages 頁面確認完整映像名稱。此處不假設尚未提供的 GitHub 帳號。

若 Package 為 Private，須先取得存取權限並登入 GHCR：

```bash
docker login ghcr.io
```

依提示輸入 GitHub 帳號及具備相應 Package 讀取權限的 Personal Access Token（classic，通常為 `read:packages`）。若 Package 為 Public 且可匿名下載，則可略過登入。不要將 Token 放入 Compose、README 或 Git。

#### 3. 下載、啟動與驗證

```bash
docker compose pull
docker compose up -d
docker compose ps
```

首次啟動將自動建表、使用 `COPY` 匯入 CSV、驗證資料並執行 `VACUUM (ANALYZE)`。等待服務狀態為 `healthy` 後，執行：

```bash
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/00-validate.sql
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/01-baseline.sql
```

如需查看初始化紀錄：

```bash
docker compose logs -f db
```

按 `Ctrl+C` 離開日誌監看，不會停止背景服務。不需要安裝 Python、手動下載 TAR 或重新執行 ETL。

不要在 Compose 指定固定 `platform`，讓 Docker 自動選擇對應架構。建議以固定版本 `1.0.0` 進行實驗，而非可能更新的 `latest`；正式報告另記錄映像 digest。

#### 4. 本機連線資訊

| 項目 | 設定 |
| --- | --- |
| Host | `localhost` |
| Port | `5432` |
| Database | `etc_lab` |
| Username | `lab` |
| Password | `lab-local-only` |

```bash
docker compose exec db psql -U lab -d etc_lab
```

本機帳密僅供課程實驗，Compose 預設綁定 `127.0.0.1`；不要將服務直接暴露至公網。本機與學校的帳密及資料庫名稱不同。

## 基準查詢

| 編號 | 查詢目的 | SQL 特性 | 候選策略 |
| --- | --- | --- | --- |
| Q1 | 特定門架、日期及小客車通行量 | WHERE、ORDER BY | 單欄、複合、覆蓋索引 |
| Q2 | 上游門架車流量與相鄰路段平均車速 | JOIN、範圍篩選 | JOIN 索引、JOIN 演算法、work_mem |
| Q3 | 小客車低速時階數最多的十個路段 | JOIN、GROUP BY、FILTER、Top-N | 部分索引、查詢改寫、物化檢視 |

`sql/01-baseline.sql` 會自動選取第一個有小客車紀錄的門架與日期，並執行三個 `EXPLAIN (ANALYZE, BUFFERS)`。該檔包含 psql 元指令（例如 `\gset`），應使用 psql 執行；DBeaver 使用者可直接執行以下固定參數版本，對應本機已觀察到的實驗參數。

### Q1：單表選擇性查詢

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT time_interval, volume
FROM public.m03a
WHERE gantry_id = '01F0005N'
  AND vehicle_type = 31
  AND time_interval >= DATE '2025-11-03'
  AND time_interval < DATE '2025-11-04'
ORDER BY time_interval;
```

### Q2：大型表 JOIN

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT v.time_interval, s.gantry_from, s.gantry_to,
       v.vehicle_type, v.volume AS upstream_volume,
       s.mean_speed, s.volume AS section_volume
FROM public.m03a v
JOIN public.m05a s
  ON (v.time_interval, v.gantry_id, v.vehicle_type) =
     (s.time_interval, s.gantry_from, s.vehicle_type)
WHERE v.time_interval >= DATE '2025-11-03'
  AND v.time_interval < DATE '2025-11-04'
  AND s.volume > 0 AND s.mean_speed > 0 AND v.volume >= 0;
```

### Q3：低速路段 Top-N 排行

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT s.gantry_from, s.gantry_to,
       COUNT(*) AS observed_intervals,
       COUNT(*) FILTER (WHERE s.mean_speed < 60) AS low_speed_intervals,
       AVG(v.volume) AS avg_upstream_volume
FROM public.m03a v
JOIN public.m05a s
  ON (v.time_interval, v.gantry_id, v.vehicle_type) =
     (s.time_interval, s.gantry_from, s.vehicle_type)
WHERE v.vehicle_type = 31
  AND s.volume > 0 AND s.mean_speed > 0 AND v.volume >= 0
GROUP BY s.gantry_from, s.gantry_to
ORDER BY low_speed_intervals DESC, s.gantry_from, s.gantry_to
LIMIT 10;
```

Q3 依有效觀測中的低速時階數排序，而非壅塞比例。若需要查看查詢實際回傳資料，可移除 `EXPLAIN (ANALYZE, BUFFERS)` 再執行；Q2 會回傳大量紀錄，建議僅在確認結果時執行完整查詢，避免不必要的網路流量。

### psql 執行計畫與輸出

若使用 psql 但只看到 `Time` 而沒有 `QUERY PLAN`，先確認輸出設定：

```text
\pset pager off
\o
```

在容器內啟動的 psql Session 可以執行 `\i /opt/lab/sql/01-baseline.sql`（連線至本機或學校皆可）。若使用宿主機的 psql，請改用 Repository 中的實際路徑 `sql/01-baseline.sql`。學校端執行原始腳本前應確認 `SET search_path TO public;`，避免指向其他 Schema。

## 查詢最佳化實驗

### 實驗分工建議

| 查詢 | 建議比較 | 研究重點 |
| --- | --- | --- |
| Q1 | 無索引、單欄、複合、Covering Index | 選擇率、Index Scan、Index Only Scan、排序 |
| Q2 | 原始計畫、JOIN 索引、不同 JOIN 演算法、work_mem | Merge / Hash / Nested Loop、磁碟排序、平行運算 |
| Q3 | 原始計畫、Partial Index、等價查詢改寫、Materialized View | 聚合、中間結果、Top-N、維護成本 |

候選索引範例位於 [`sql/02-index-examples.sql`](sql/02-index-examples.sql)，預設為註解，需自行選擇執行。索引不保證加速；應以實測說明有效與失效的條件。

例如 Q1 的複合索引策略（建議只在獨立 Docker 執行）：

```sql
CREATE INDEX idx_q1_composite
ON public.m03a (gantry_id, vehicle_type, time_interval);
ANALYZE public.m03a;
```

執行完全相同的 Q1，記錄 Execution Plan 及 Execution Time，再移除該次實驗自行建立的索引或還原獨立容器。學校共用環境不得擅自刪除他人索引或修改其他資料表。

### 實驗控制與紀錄

1. 使用相同資料、相同 SQL 參數及相同主機，先取得無實驗索引的 Baseline。
2. 每次變更單一策略；控制其他索引、資料庫參數、平行設定及快取條件。
3. 各策略至少重複五次，記錄每次時間及中位數；可先暖機並清楚標示。不要在共用學校伺服器上為了冷快取測試重啟服務或清除全域快取。
4. 以 `EXPLAIN (ANALYZE, BUFFERS)` 的 **Execution Time** 為主要效能指標，另記錄 Planning Time、Actual Rows、Scan / Join Type、Shared Hit / Read Blocks、Temp Blocks。
5. 確認最佳化前後查詢結果等價；索引或物化檢視另記錄建置、儲存及維護成本。
6. 保存執行計畫、SQL、實際畫面與結論。若在學校資料庫進行正式實驗，應在相近負載條件下協調執行順序。

Speedup = Baseline Execution Time / Optimized Execution Time。

| Query | Strategy | Baseline median (ms) | Optimized median (ms) | Speedup | Execution Plan |
| --- | --- | ---: | ---: | ---: | --- |
| Q1 | 待實驗 | — | — | — | — |
| Q2 | 待實驗 | — | — | — | — |
| Q3 | 待實驗 | — | — | — | — |

## 初步測試結果

### 實驗環境

| 設定 | 本機 Docker | 學校 PostgreSQL |
| --- | --- | --- |
| PostgreSQL | 17.12 | 16.4 |
| Architecture | aarch64 (ARM64) | x86_64 (AMD64) |
| shared_buffers | 128 MB | 2 GB |
| work_mem | 4 MB | 4 MB |
| max_parallel_workers_per_gather | 2 | 2 |

### 本機 Docker：伺服器端 Execution Time

| 查詢 | Execution Time (ms) | Actual output rows | 主要執行計畫特徵 |
| --- | ---: | ---: | --- |
| Q1 | 11.301 | 288 | Parallel Seq Scan、Sort、Gather Merge |
| Q2 | 1,088.175 | 476,189 | Merge Join、External Merge Sort、Materialize |
| Q3 | 240.369 | 10 | Merge Join、GroupAggregate、Top-N Heapsort |

Q2 觀察到 temporary blocks read = 10,877、written = 11,224；Q3 亦有磁碟排序。可針對記憶體、掃描與 JOIN 執行計畫進行後續實驗。這些為一次實際執行紀錄，不是正式 benchmark 中位數。

### 學校 PostgreSQL：psql 客戶端時間

| 查詢 | 第一次 Time (ms) | 第二次 Time (ms) |
| --- | ---: | ---: |
| Q1 | 152.932 | 39.255 |
| Q2 | 1,102.081 | 1,544.909 |
| Q3 | 434.358 | 424.860 |

三個基準查詢均已成功執行兩次；目前提供的學校紀錄未顯示 Execution Plan，尚需取得完整 `EXPLAIN ANALYZE` 結果。

> [!IMPORTANT]
> 上方兩張表採用不同時間指標：本機為 PostgreSQL 伺服器端 Execution Time，學校為 psql 客戶端 Time（包含通訊等額外成本）。不能直接比較、計算跨環境 Speedup 或推論哪個環境較快。正式實驗須統一測量方式，並考量 PostgreSQL 版本、CPU、記憶體、磁碟及共享伺服器負載的差異。

## 從原始碼建置

本節供維護者或需要自行更換資料集的組員使用。一般組員使用「快速開始」即可。

### 1. 環境需求

Python 3.10+、Docker 與 Compose、足夠磁碟空間、可連線官方資料下載站。ETL 僅使用 Python 標準函式庫。請確認使用已修正每日壓縮檔下載及日期解析的 `scripts/prepare_data.py`。

### 2. 下載與 ETL

在專案根目錄執行（Windows 如使用 `python` 或 `py -3`，請相應替換）：

```bash
python3 scripts/prepare_data.py --start 2025-11-03 --end 2025-11-04
```

`--end` 為不含當日的上界。上述一天資料已成功下載及驗證。下載器支援 `--workers`（1–4，預設 3）、`--cache` 與 `--offline`。每日壓縮檔來源與預設快取路徑為：

```text
https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/M03A_20251103.tar.gz
https://tisvcloud.freeway.gov.tw/history/TDCS/M05A/M05A_20251103.tar.gz

raw/M03A/M03A_20251103.tar.gz
raw/M05A/M05A_20251103.tar.gz
```

已下載的檔案可離線重用：

```bash
python3 scripts/prepare_data.py --start 2025-11-03 --end 2025-11-04 --offline
```

程式檢查每天 288 個 CSV 及檔名與時階一致性，將 `YYYY/MM/DD HH:MM` 等時間格式正規化，合併為 `data/m03a.csv.gz`、`data/m05a.csv.gz`，並產生 `data/manifest.json`。缺檔或資料格式異常時停止，不使用合成資料補足。

### 3. 建置與啟動本機映像

確認三個 ETL 輸出檔存在；使用原始 `compose.yaml`（`image: etc-postgres-lab:1.0`），而非已改用 GHCR 的副本。

```bash
docker build -t etc-postgres-lab:1.0 .
docker compose up -d
docker compose logs -f db
```

映像內包含 Gzip CSV、Manifest、建表與匯入腳本及 SQL。首次啟動時，官方 PostgreSQL entrypoint 自動建表、COPY、驗證、VACUUM ANALYZE，並建立健康檢查用的 ready 標記。資料寫入 Docker Volume，而非直接封裝已運行的 PGDATA。

```bash
docker compose ps
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/00-validate.sql
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/01-baseline.sql
```

若已存在舊資料庫 Volume，初始化不會重新執行；如需重建，先備份再參考「重設實驗環境」。

## 維護者發布流程

### GHCR 跨平台發布

目前維護者已回報完成 GHCR 發布，本節僅供未來版本重建，不需每位組員執行。

確認基礎映像版本（原始 Dockerfile 為 `postgres:17-bookworm`）。正式重建時建議固定已確認存在的 PostgreSQL patch tag 或基礎映像 digest，並記錄實際版本，避免浮動標籤造成版本漂移。不要未經驗證便宣稱 GHCR 內所有映像皆為 17.12。

Mac/Linux shell 範例：

```bash
export GITHUB_USER="your-lowercase-github-owner"
docker login ghcr.io -u "$GITHUB_USER"
docker buildx ls
```

如尚未建立 `etc-lab-builder`：

```bash
docker buildx create --name etc-lab-builder --driver docker-container --use
```

若已存在則執行 `docker buildx use etc-lab-builder`，不需重建。

```bash
docker buildx inspect --bootstrap
docker buildx build --builder etc-lab-builder --platform linux/amd64,linux/arm64 -t ghcr.io/$GITHUB_USER/etc-postgres-lab:1.0.0 --push .
docker buildx imagetools inspect ghcr.io/$GITHUB_USER/etc-postgres-lab:1.0.0
```

發布需 Package 寫入權限（PAT classic 通常使用 `write:packages`）；如有新內容應採新版本標籤，不覆蓋既有實驗版本。檢查 manifest 是否包含兩種平台，並於各原生平台驗證首次初始化、筆數及基準查詢。Package 存取權限依組內需求設定。

### 學校資料庫部署紀錄

已完成的移轉方式為使用 Docker 內的 PostgreSQL Client 連線至學校 PostgreSQL 16.4，在既有 `project_3.public` 內建立兩張表，透過 client-side `\copy ... FROM PROGRAM` 傳送映像中的 Gzip CSV。未新建 Database 或 Schema，也未使用 `pg_dump` 跨主要版本還原。

以下僅為已採用方式的紀錄，**不要在已匯入的學校資料庫再次執行匯入**。維護者未來如需重建，必須事先確認目標表為新建空表或另行安排經授權的移轉計畫。

```text
\copy public.m03a (time_interval, gantry_id, direction, vehicle_type, volume) FROM PROGRAM 'gzip -dc /opt/etc-data/m03a.csv.gz' WITH (FORMAT csv)
\copy public.m05a (time_interval, gantry_from, gantry_to, vehicle_type, mean_speed, volume) FROM PROGRAM 'gzip -dc /opt/etc-data/m05a.csv.gz' WITH (FORMAT csv)
```

`\copy` 為 psql 客戶端指令，解壓縮程式運行於本機 Docker，不需要學校伺服器端程式執行權限。匯入後對兩張表個別執行 `VACUUM (ANALYZE)`，並核對筆數與時間範圍。若採 transaction 且發生錯誤，應先 `ROLLBACK` 並找出首個錯誤，再檢查筆數避免重複匯入。

### Git 管理與安全

GitHub 保存程式碼、SQL、文件及適當去識別的實驗紀錄；GHCR 保存容器映像。原始壓縮檔、CSV、備份、TAR、密碼、Token、私有連線設定及含敏感資訊的日誌不應提交 Git。若新增 `.env`、`backup/` 等本機檔案，請先確認 `.gitignore` 已涵蓋。

## 重設實驗環境

以下只適用於**自己的本機 Docker Compose**，不適用於學校 PostgreSQL。

保留資料並停止服務：

```bash
docker compose down
```

> [!CAUTION]
> 以下指令會永久刪除本 Compose 專案的資料庫 Volume，包含自行建立的索引及資料。先備份必要 SQL 與實驗結果，確認目前 Compose 專案為自己的實驗環境。

還原無實驗索引的 Baseline：

```bash
docker compose down -v
docker compose up -d
```

## 常見問題

| 問題 | 處理方式 |
| --- | --- |
| `docker load` 找不到 TAR | 一般組員直接使用 GHCR 與 `docker compose pull`，不需要 TAR。 |
| GHCR denied / unauthorized | 確認映像完整名稱、Package 可見性、帳號與讀取權限。 |
| `buildx create` 顯示 existing instance | 使用 `docker buildx use etc-lab-builder`，再 `inspect --bootstrap`。 |
| `HTTP 404` | 確認官方每日壓縮檔日期及 URL；使用最新版 ETL，不逐一猜測 CSV URL。 |
| `Invalid isoformat string` | 使用支援斜線日期及時間正規化的最新版 ETL。 |
| `unhealthy` | 查看 `docker compose logs db`，確認資料匯入、驗證及 ready 標記。 |
| Port 5432 已被占用 | 將 Compose Host Port 改為例如 `127.0.0.1:15432:5432`，並同步修改本機 Client 連線埠。 |
| 新映像啟動後仍看到舊資料 | 舊 Volume 不會重新初始化；先備份，再重設自己的 Volume。 |
| 學校 psql 顯示 `=!>` / transaction aborted | 先 `ROLLBACK`，找出第一個錯誤並核對資料筆數，不要盲目重複匯入。 |
| psql 只顯示 Time | 檢查 `\pset pager off`、`\o`，重新執行 EXPLAIN。 |
| Windows 無法使用反斜線換行 | 使用 README 的單行 Docker 指令；psql 反斜線元指令須在 psql Session 執行。 |

## 開發進度

- [x] M03A / M05A 真實資料下載與 ETL 驗證
- [x] Docker 映像建置、初始化、1,130,400 筆資料匯入
- [x] ARM64 本機三組 Baseline Execution Plan
- [x] GHCR 跨平台發布（維護者回報）
- [x] 學校 `project_3.public` 兩張資料表匯入與筆數驗證
- [x] 學校三組 Baseline 查詢執行兩次
- [ ] AMD64 原生環境運行驗證
- [ ] 學校完整 Execution Plan 與伺服器端 Execution Time 紀錄
- [ ] 組員最佳化實驗、正式 benchmark、截圖與課程報告

## 資料授權與引用

資料提供機關：交通部高速公路局。原始資料及權利依官方資料集公告授權條款辦理；發布或再散布含資料映像時，請確認適用授權、來源標示及必要限制。程式碼授權尚未指定，公開 Repository 不代表自動授予開放原始碼授權。

- [TDCS M03A 歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/)
- [TDCS M05A 歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M05A/)
- [TDCS 使用手冊 V3.0（2015 年）](https://www.freeway.gov.tw/UserFiles/File/TIMCCC/TDCS%E4%BD%BF%E7%94%A8%E6%89%8B%E5%86%8A%28tanfb%29v3.0.pdf)
- [PostgreSQL 16 Documentation](https://www.postgresql.org/docs/16/)
- [PostgreSQL 17 Documentation](https://www.postgresql.org/docs/17/)
- [Docker Official Image: PostgreSQL](https://hub.docker.com/_/postgres)
- [Docker Multi-platform builds](https://docs.docker.com/build/building/multi-platform/)
- [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

---

本專案僅供資料庫課程教學與查詢最佳化實驗使用，非高速公路局官方系統。
