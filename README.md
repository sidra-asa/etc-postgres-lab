# ETC PostgreSQL Lab

國道車流量與交通壅塞分析及 PostgreSQL 查詢最佳化實驗環境

![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Status-Build%20Kit-orange)

## 專案簡介

本專案以交通部高速公路局公開的 ETC 交通資料（Traffic Data Collection System, TDCS）為基礎，建立可重現的 PostgreSQL 資料庫實驗環境，探討國道上游門架車流量與下游路段車速的關係，以及不同 SQL 查詢最佳化策略的效能差異。

透過 Docker 封裝 PostgreSQL、資料集、資料庫綱目與初始化腳本，讓組員能在相同的軟體及資料基準下，獨立進行索引、JOIN 與查詢改寫實驗，不必各自下載及整理大量原始資料。

> [!NOTE]
> 目前 Repository 為建置套件（Build Kit），尚未包含已驗證的真實資料或預建 Docker Image。正式映像須完成資料下載、匯入、筆數驗證及基準查詢測試後再發佈。

## 目錄

- [專案目標](#專案目標)
- [資料來源](#資料來源)
- [資料庫綱目](#資料庫綱目)
- [系統架構](#系統架構)
- [專案結構](#專案結構)
- [快速開始](#快速開始)
- [從原始碼建置](#從原始碼建置)
- [資料庫連線](#資料庫連線)
- [查詢最佳化實驗](#查詢最佳化實驗)
- [重設實驗環境](#重設實驗環境)
- [常見問題](#常見問題)
- [資料授權與引用](#資料授權與引用)

## 專案目標

| 課程作業要求 | 本專案規劃 |
| --- | --- |
| 使用公開資料集 | 高速公路局 TDCS M03A、M05A |
| 至少兩張資料表 | `m03a`、`m05a` |
| 至少一張表超過 100,000 筆 | 初始化時以實際筆數驗證 |
| 使用大型資料表設計至少三個查詢 | 選擇性查詢、多表 JOIN、彙總排行 |
| 比較多種查詢最佳化策略 | B-tree、複合索引、覆蓋索引、部分索引、JOIN 演算法及查詢改寫等候選策略 |
| 呈現實驗結果與結論 | `EXPLAIN (ANALYZE, BUFFERS)`、執行時間、截圖與效能分析 |

本專案的重點是資料庫查詢最佳化，而非建立交通壅塞預測模型。實際資料筆數、最佳化效果及報告結論皆以執行結果為準。

## 資料來源

| 資料集 | 說明 | 統計粒度 | 官方來源 |
| --- | --- | --- | --- |
| M03A | 各類車種通行量統計 | 每五分鐘、單一門架、車種 | [歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/) |
| M05A | 站間各車種平均行駛車速 | 每五分鐘、相鄰門架路段、車種 | [歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M05A/) |

預計先使用連續七天資料進行實驗；日期及實際筆數以建置時產生的 `data/manifest.json` 為準。每張表每天預期有 288 個五分鐘 CSV 檔案。程式遇到缺檔或格式異常時會停止，不使用合成資料填補。

## 資料庫綱目

### `m03a` — 門架車流量

| 欄位 | PostgreSQL 型態 | 說明 |
| --- | --- | --- |
| `time_interval` | `timestamp` | 五分鐘統計時階 |
| `gantry_id` | `text` | ETC 門架編號 |
| `direction` | `text` | 行車方向 |
| `vehicle_type` | `smallint` | 車種代碼 |
| `volume` | `integer` | 門架通行車輛數 |

候選鍵：`(time_interval, gantry_id, vehicle_type)`。

### `m05a` — 路段車速

| 欄位 | PostgreSQL 型態 | 說明 |
| --- | --- | --- |
| `time_interval` | `timestamp` | 五分鐘統計時階 |
| `gantry_from` | `text` | 上游門架編號 |
| `gantry_to` | `text` | 下游門架編號 |
| `vehicle_type` | `smallint` | 車種代碼 |
| `mean_speed` | `numeric` | 路段平均車速（km/h），允許 NULL |
| `volume` | `integer` | 路段統計車輛數 |

候選鍵：`(time_interval, gantry_from, gantry_to, vehicle_type)`。

### 資料關聯

```mermaid
erDiagram
    M03A ||--o{ M05A : "logical matching"
    M03A {
        timestamp time_interval
        text gantry_id
        text direction
        smallint vehicle_type
        integer volume
    }
    M05A {
        timestamp time_interval
        text gantry_from
        text gantry_to
        smallint vehicle_type
        numeric mean_speed
        integer volume
    }
```

上述為概念上的關聯，而非已建立的外鍵約束。實際資料可能缺少對應紀錄，初始化只驗證候選鍵唯一性及至少存在有效 JOIN 紀錄，不保證完全參照完整性。JOIN 使用相同時階、上游門架及車種：

```sql
ON v.time_interval = s.time_interval
AND v.gantry_id = s.gantry_from
AND v.vehicle_type = s.vehicle_type
```

> [!IMPORTANT]
> M03A 為門架層級統計，M05A 為路段層級統計。JOIN 後的門架車流量及路段車速不保證來自完全相同的一批車輛；觀察到的關聯亦不代表因果關係。
>
> Baseline 刻意不建立主鍵索引、外鍵或實驗用索引，以便比較原始 Heap Table 與不同索引策略的效能。候選鍵仍會在匯入時驗證。

## 系統架構

```mermaid
flowchart TD
    A["TDCS 公開 CSV：M03A / M05A"] --> B["Python ETL：下載、驗證、合併"]
    B --> C["Gzip 資料與 manifest.json"]
    C --> D["Docker build：PostgreSQL 17"]
    D --> E["Docker Image / TAR"]
    E --> F["組員 A：獨立 Container"]
    E --> G["組員 B：獨立 Container"]
    E --> H["組員 C：獨立 Container"]
    F --> I["COPY、驗證、VACUUM ANALYZE"]
    G --> J["COPY、驗證、VACUUM ANALYZE"]
    H --> K["COPY、驗證、VACUUM ANALYZE"]
```

映像內封裝壓縮 CSV，不直接封裝運行中的 PostgreSQL 資料目錄。首次啟動時，官方 PostgreSQL 初始化機制會自動建表、匯入資料並驗證，資料庫存放於各自的 Docker Volume。

## 專案結構

```text
etc-postgres-lab/
├── Dockerfile                  # PostgreSQL 17 映像建置
├── compose.yaml                 # 本機服務、Volume、健康檢查
├── .dockerignore
├── .gitignore
├── README.md
├── data/                       # ETL 執行後產生，不提交 Git
│   ├── m03a.csv.gz
│   ├── m05a.csv.gz
│   └── manifest.json
├── init/
│   ├── 01-schema.sql            # 建立資料表
│   └── 02-import.sh             # COPY、驗證及統計資訊更新
├── scripts/
│   └── prepare_data.py          # Python 下載與資料處理
└── sql/
    ├── 00-validate.sql          # 資料品質及筆數驗證
    ├── 01-baseline.sql          # 三個基準查詢及執行計畫
    └── 02-index-examples.sql    # 候選索引（預設為註解）
```

## 快速開始

### 組員使用預建映像

此方式需先取得組內已建置且驗證完成的 `etc-postgres-lab.tar` 及本 Repository 的 `compose.yaml`。目前尚未發佈該映像。組員只需安裝 [Docker Desktop](https://www.docker.com/products/docker-desktop/) 或 Docker Engine + Compose，不需要 Python。

在 `compose.yaml` 所在目錄執行：

```bash
docker load -i etc-postgres-lab.tar
docker compose up -d
docker compose logs -f db
```

按 `Ctrl+C` 離開日誌追蹤不會停止背景執行的服務。首次啟動需匯入資料；以服務健康狀態確認初始化是否成功：

```bash
docker compose ps
```

當服務顯示 `healthy` 後，執行資料驗證及基準查詢：

```bash
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/00-validate.sql
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/01-baseline.sql
```

若尚未取得預建映像，請依下節從原始碼建置。

## 從原始碼建置

### 1. 環境需求

- Python 3.10 以上（下載程式僅使用 Python 標準函式庫）
- Docker Engine 或 Docker Desktop，含 Docker Compose
- 足夠的磁碟空間存放原始 CSV、壓縮資料、映像及資料庫 Volume
- 可存取高公局資料下載網站的網路連線

### 2. 取得原始碼

從 GitHub 下載 Repository ZIP 並解壓縮，或使用 Repository 頁面的 **Code → Clone** 複製 Git URL，執行 `git clone`。接著在終端機進入包含 `Dockerfile` 的專案根目錄。

### 3. 下載及處理資料

先以一天測試下載，再改為正式資料區間。以下日期為示例，尚未確認官方檔案可用性；`--end` 為不包含當日的上界。

```bash
python scripts/prepare_data.py --start 2025-11-03 --end 2025-11-04
```

七天資料的建置範例：

```bash
python scripts/prepare_data.py --start 2025-11-03 --end 2025-11-10
```

Linux/macOS 若使用 `python3` 指令，請相應替換 `python`。下載器預設使用三個工作執行緒，支援 `--workers`（1–4）、`--cache` 及 `--offline`；已成功下載並驗證的檔案可在下次執行時重用。

若已依官方允許方式手動下載 CSV，可放置於以下目錄：

```text
raw/M03A/YYYYMMDD/hh/TDCS_M03A_YYYYMMDD_hhmmss.csv
raw/M05A/YYYYMMDD/hh/TDCS_M05A_YYYYMMDD_hhmmss.csv
```

離線處理：

```bash
python scripts/prepare_data.py --start 2025-11-03 --end 2025-11-10 --offline
```

成功後會產生 `data/m03a.csv.gz`、`data/m05a.csv.gz` 及 `data/manifest.json`。Manifest 包含來源、資料期間、筆數、檔案數與 SHA-256 雜湊值。建置前請確認三者皆存在，且日期、筆數符合預期。

### 4. 建置並啟動 Docker Image

```bash
docker build -t etc-postgres-lab:1.0 .
docker compose up -d
docker compose logs -f db
```

第一次啟動時，初始化腳本會依序：

1. 建立 `m03a`、`m05a`。
2. 解壓縮 CSV 並透過 PostgreSQL `COPY FROM STDIN` 批次匯入。
3. 驗證兩表皆非空、至少一表超過 100,000 筆、候選鍵無重複及存在有效 JOIN。
4. 執行 `VACUUM (ANALYZE)`，更新最佳化器統計資訊。
5. 寫入初始化完成標記，供 Compose 健康檢查使用。

### 5. 驗證並發佈映像

```bash
docker compose ps
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/00-validate.sql
docker compose exec -T db psql -U lab -d etc_lab -f /opt/lab/sql/01-baseline.sql
docker image inspect etc-postgres-lab:1.0 --format '{{.Id}} {{.Architecture}}'
```

確認實際資料、SQL 執行及健康檢查皆通過後，匯出映像：

```bash
docker save -o etc-postgres-lab.tar etc-postgres-lab:1.0
```

將 TAR、`compose.yaml`、README 及資料 Manifest 提供給組員。請記錄映像 ID、架構與資料雜湊值。`docker save` 匯出的是映像，不會包含已運行的資料庫 Volume；組員第一次啟動仍會自動初始化。

建議 GitHub Repository 僅保存原始碼，原始資料、壓縮 CSV 與 TAR 不直接提交 Git（現有 `.gitignore` 已排除）。確認資料再散布權限後，可考慮透過 GitHub Releases（受單檔大小限制）、組內檔案分享服務或 GitHub Container Registry（GHCR）分發。現階段尚未配置 GHCR 或 CI/CD 工作流程。

## 資料庫連線

| 項目 | 設定 |
| --- | --- |
| DBMS | PostgreSQL 17 |
| Host | `localhost` |
| Port | `5432` |
| Database | `etc_lab` |
| Username | `lab` |
| Password | `lab-local-only` |

可使用 [DBeaver Community](https://dbeaver.io/download/) 或 pgAdmin 連線，也可直接使用容器內的 `psql`：

```bash
docker compose exec db psql -U lab -d etc_lab
```

```sql
SELECT COUNT(*) FROM m03a;
SELECT COUNT(*) FROM m05a;
```

在 `psql` 中輸入 `\q` 離開。

> [!WARNING]
> 預設連線僅綁定 `127.0.0.1`，帳密僅供本機課程實驗。請勿直接部署至公網或用於正式營運環境。

## 查詢最佳化實驗

### Baseline Queries

| 編號 | 查詢目的 | SQL 特性 | 候選最佳化策略 |
| --- | --- | --- | --- |
| Q1 | 特定門架、日期及小客車車流量 | WHERE、ORDER BY | 單欄索引、複合索引、覆蓋索引 |
| Q2 | 指定日期的上游門架流量與路段車速 | JOIN、時間範圍篩選 | JOIN 欄位索引、JOIN 演算法 |
| Q3 | 小客車低速時階數最多的十個路段 | JOIN、GROUP BY、FILTER、Top-N | 部分索引、查詢改寫、Materialized View |

`sql/01-baseline.sql` 會從資料中選取一個實際存在的小客車門架及日期，並為三個查詢執行 `EXPLAIN (ANALYZE, BUFFERS)`。Q3 的低速門檻暫定為 60 km/h，並非官方壅塞判定標準；排行依低速時階數而非壅塞比例。Q2、Q3 排除無有效路段流量或非正車速等紀錄，實際分析條件須依資料品質檢視結果確認。

### 實驗範例：Q1 複合索引

先在無相關索引的 baseline 記錄執行計畫，再建立候選索引：

```sql
CREATE INDEX idx_q1_composite
ON m03a (gantry_id, vehicle_type, time_interval);

ANALYZE m03a;
```

重複執行相同的 Q1 查詢，對照執行時間與執行計畫。其他索引範例參考 [`sql/02-index-examples.sql`](sql/02-index-examples.sql)；該檔預設為註解，不會自動建立索引。

各策略應在獨立或已還原的 baseline 下測試，避免累積索引干擾最佳化器的選擇。若使用 DBeaver，需將 baseline 腳本中的 `psql` 變數與元指令轉換為實際查詢值或移除元指令。

### 效能衡量與實驗紀錄

- 使用 `EXPLAIN (ANALYZE, BUFFERS)` 記錄 Planning Time、Execution Time、Scan/Join Type、Actual Rows、Shared Hit/Read Blocks。
- 各策略至少重複五次，報告中位數；記錄快取狀態、索引大小、建立時間及硬體與 Docker 資源設定。
- 確認最佳化前後查詢結果等價；Materialized View 另須記錄建立、刷新及儲存成本。
- 同一策略的前後比較應使用同一台主機及相同查詢參數。Docker 不會消除 CPU、記憶體、磁碟與架構差異。

加速倍率（Speedup）＝基準執行時間 ÷ 最佳化後執行時間。

| Query | Strategy | Baseline (ms) | Optimized (ms) | Speedup | Execution Plan |
| --- | --- | ---: | ---: | ---: | --- |
| Q1 | 待實驗 | — | — | — | — |
| Q2 | 待實驗 | — | — | — | — |
| Q3 | 待實驗 | — | — | — | — |

目前尚無實測效能數據。建立索引不保證查詢加速；應根據選擇率、執行計畫及實際資源使用情形解釋結果。

## 重設實驗環境

停止服務但保留資料：

```bash
docker compose down
```

> [!CAUTION]
> 下列指令會永久刪除本 Compose 專案的資料庫 Volume，包含自行建立的索引、資料表及資料。請先備份 SQL、實驗數據與必要資料。

重新建立無實驗索引的 baseline：

```bash
docker compose down -v
docker compose up -d
```

## 常見問題

| 問題 | 處理方式 |
| --- | --- |
| Docker build 找不到 CSV 或 Manifest | 先完成 `prepare_data.py`，確認 `data/` 內三個必要檔案存在。 |
| 官方資料下載逾時或缺檔 | 確認日期及官方目錄，重新執行以重用快取，或依官方允許方式手動下載後使用 `--offline`。 |
| Container 顯示 unhealthy | 檢查 `docker compose logs db`；確認是否完成匯入、驗證及 ready 標記。初始化失敗後須修正原因，再重設 Volume。 |
| 5432 Port 已被占用 | 修改 `compose.yaml` 的 Host Port，例如 `127.0.0.1:15432:5432`，並同步修改客戶端連線埠。 |
| 換資料集後仍看見舊資料 | 既有 Volume 不會重新執行初始化。先建置新映像，備份後重設 Volume。 |
| Apple Silicon 與 x86 電腦混用 | TAR 為單平台映像；優先各自建置原生架構版本，或另行配置多架構映像。不同架構的執行時間不宜直接比較。 |

## 開發進度

- [x] M03A / M05A 資料庫綱目設計
- [x] Python ETL、Dockerfile、Compose 及初始化腳本
- [x] 三組基準查詢及候選索引範例
- [ ] 下載並驗證實際公開資料
- [ ] Docker Image 建置及 PostgreSQL 整合測試
- [ ] 確認作業資料量要求與 SQL 查詢結果
- [ ] 發佈組內共用 Baseline Image
- [ ] 完成查詢最佳化實驗與報告

## 資料授權與引用

資料提供機關：交通部高速公路局。原始資料及其權利依各官方資料集公告的授權條款辦理；再散布資料或含資料映像前，請確認授權條件、來源標示及必要限制。

- [TDCS M03A 歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M03A/)
- [TDCS M05A 歷史資料](https://tisvcloud.freeway.gov.tw/history/TDCS/M05A/)
- [TDCS 使用手冊 V3.0（2015 年）](https://www.freeway.gov.tw/UserFiles/File/TIMCCC/TDCS%E4%BD%BF%E7%94%A8%E6%89%8B%E5%86%8A%28tanfb%29v3.0.pdf)
- [PostgreSQL 17 Documentation](https://www.postgresql.org/docs/17/)
- [Docker Official Image: PostgreSQL](https://hub.docker.com/_/postgres)

本專案程式碼授權尚未指定，待 Repository 維護者確認；公開 Repository 不代表自動授予開放原始碼授權。

---

本專案為資料庫課程教學及查詢最佳化實驗用途，非高速公路局官方系統。
