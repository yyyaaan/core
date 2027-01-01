# Core Infrastructure - Kubernetes

Recommended to use git ops only! That is:
- Only install ArgoCD with `kubectl` commandline, plus the known name spaces and secrets injection
- Everything else via ArgoCD


1. Check domain is correct under infra/bootstrap
2. run `task bootstrap(-test)`
3. visit argocd `task infra:argocd:login`
4. sync in order: traefik, cert-cloudflare-etc ...
3. after approving envs, disable configs.cm.admin.enabled in argocd.yaml


## Memo

- Namespaces required
- Local manifest deployments: Cloudflare tunnel and the Traefik force-https middleware
- Helm chart with value files: Argo CD

> Argo CD using community managed helm chart, which is arguably anti-pattern.

Google OAuth client callback URLs: `https://cd.yan.fi/auth/callback` (ArgoCD) and `https://<team>.cloudflareaccess.com/cdn-cgi/access/callback` (Cloudflare Access)

## Restic Backup Repository

The backup is organized in repo on Backblaze storage bucket (S3 compatible). The backup repo must be manually setup beforehand.

```
# restic repo one time setup, providing all necessary evn vars
restic -r s3:s3.eu-central-003.backblazeb2.com/BucketNameHere init
```

Retention: after each nightly backup the CronJob runs `restic forget --keep-daily=7 --keep-weekly=4 --prune` (`restic.retention` in `values.yaml`). The policy applies per host+paths group: prod snapshots use host `scheduled-backup`, test writes to the same repo as `scheduled-backup-test` with retention off, so test never deletes and never counts as a prod daily. Snapshots taken by hand with another host or other paths are not thinned. Check that the Backblaze bucket lifecycle actually deletes old file versions ("Keep only the last version"), or pruned data may only be hidden and still billed.

The Ring snapshots collected by `apps/bash-poller` are backed up to the same repo as a snapshot of their own (`restic.hostPathRing`, empty to skip), so the configs keep their host+paths group.

## Networking with Cloudflare

Tunnel routes, DNS and Cloudflare Access (who may open which hostname) are code in `terraform/`, applied by the `tofu` GitHub workflow; see `terraform/README.md`. By hand, once: create the tunnel in Zero Trust and put its token in `credentials/cloudflare.env`.

A fresh cluster with a new tunnel: every route points at `http://traefik.traefik.svc.cluster.local:8080`.

### Home Assistant behind Cloudflare Access (not done)

`h.yan.fi` is public at the edge and relies on Home Assistant's own login. Findings from the 2026-11 migration, for a later round:

- Access on the app's hostname breaks the companion app. It is a WebView plus a native background client (location, sensors, notification actions, widgets, watch); Access needs an interactive browser login and a cookie, which the background client cannot do. Reports: login loops, or it works until the session expires.
- Service-token headers in the app are not possible; both the Android and the iOS pull requests for custom headers were rejected.
- IP-bypass automation (a phone shortcut updating a Cloudflare list) works for some but is fragile, and carrier IPs are shared with strangers. Avoid.
- Hardening that does not touch the app: MFA, IP banning with a login-attempt threshold (needs the real client address, see the manual checks below), Cloudflare WAF rules (geo-restriction, rate limit on `/auth/*`).
- Real edge auth: split the hostnames. Browsers use one behind Access; the app uses a second that requires an mTLS client certificate (Cloudflare issues them, enforced by a WAF rule on `cf.tls_client_auth.cert_verified`), with `/api/webhook/*` exempted only if background updates fail without it. All family phones are iOS, where client certificates arrived in app version 2026.4 as experimental; use an EC key (the one reported WebSocket failure was RSA-2048).
- Pilot on one phone for two weeks first: background location, actionable notifications, widgets, watch, behaviour after a reboot, certificate renewal.
- Starting points: [mTLS guide](https://community.home-assistant.io/t/secure-remote-access-with-cloudflare-tunnel-and-mtls/1024873), [iOS secure channel thread](https://community.home-assistant.io/t/secure-communication-channel-for-ios-app/785129?page=4), [Cloudflare mTLS](https://developers.cloudflare.com/api-shield/security/mtls/configure/).

## Install `k3s` on Raspberry Pi

Raspberry Pi OS Lite is recommended for resource conservation. __DISABLE k3s default traefik__ to keep 80/443 port untouched.

Official docs at https://docs.k3s.io/installation/requirements?os=pi, and at a glance:
- check: /boot/firmware/cmdline.txt to have additional `cgroup_memory=1 cgroup_enable=memory` , and it may already exists
- check: `sudo modprobe vxlan`, if only on ERROR `sudo modprobe vxlan`
- install `curl -sfL https://get.k3s.io | sh -s - --disable traefik`

### Port configured in traefik (8080 8443 in current taskfile)

### Connecting to K3s remotely

```
sudo cat /etc/rancher/k3s/k3s.yaml
# copy as pi-config, update IP adress
```

registered to mac profile

```
nano ~/.zshrc
export KUBECONFIG=~/.kube/config:~/.kube/pi-config

# use context!
kubectl config get-contexts
kubectl config use-context pi-cluster
```

## Additional Manual Checks for Infra Upgrade

Manual update non-git:
- storageClassName for mariadb persistent volume
- mqtt-service or mqtt-service.home-internal or mqtt-service.home-internal.svc.cluster.local (mqtt://...:1883)
- play/public/spot & water.jpg update path in HA
- frigate `config.yaml`: `auth.enabled: false` and `proxy.default_role: admin` (Cloudflare Access is the login)
- homebridge `config.json`: UI platform `"auth": "none"`
- HA, in the UI (Settings > System > Network > HTTP server; YAML `http:` is gone since 2026.8): "Trust X-Forwarded-For" on and "Trusted proxies" `10.42.0.0/16` (the pod network: Traefik and cloudflared), so HA sees the visitor's address instead of a proxy's. Traefik is told to keep the forwarded address in `gitops-config/bootstrap-cluster/apps.yaml`; without both, a login ban hits the shared proxy address and locks everyone out

Gitignored
- config/ha/secrets.yaml updated mariadb address
- config/frigate/config.yaml updated mqtt address

HA tasks
- change MQTT address

## MariaDB migration with existing data

### Prepare Database Dump

```
# stop the service, double check volume name (compose may prefix with project)
# docker system df -v | sed -n '/VOLUME NAME/,/^ *$/p'
docker run --rm -v home_mariadb_data:/source -v $(pwd):/backup alpine tar -cvf /backup/mariadb-backup.tar -C /source .
```

### Migration (with helm values)

Set Helm Chart Values:
- migrationState.migrationPodEnabled (true)
- migrationState.completed (false)

Apply upgrade the cluster

```
kubectl cp mariadb-backup.tar home-internal/migration-pod:/data/mariadb-backup.tar
kubectl exec -it migration-pod -n home-internal -- bash

# Inside the pod, run these commands:
cd /data
tar xvf mariadb-backup.tar
rm mariadb-backup.tar
chown -R 999:999 /data
exit

kubectl delete pod migration-pod -n home-internal 
```

### Ready to Start the Services

Set Helm Chart Values:
- migrationState.migrationPodEnabled (false)
- migrationState.completed (true)

Apply upgrade the cluster


```
# to verify user & data
kubectl exec -it -n home-internal deployment/mariadb -- mariadb -u homeassistant -p
SHOW DATABASES;
USE homeassistant;
SHOW TABLES;
SELECT COUNT(*) FROM statistics;
SELECT COUNT(*) FROM statistics_runs;
```


## Note on Home Assistant user files

copying must preserve permissions

```
# create dump
sudo tar --exclude "backups" -cvpzf ha_config.tar.gz -C ./config/ha .
# unzip dump
tar -xzpvf ha_config.tar.gz -C ./config/ha
```

## Database Migration: `sqlite` to `mariadb`

The following script describe the steps to migrate home assistant database, as well as a few checks.

Required python packages: `pip install pandas sqlalchemy pymysql`.

### Backup Command

Approach 1: MariaDB Dump

```bash
docker exec mariadb mariadb-dump -u root -p'YOUR_ROOT_PASSWORD' --all-databases | gzip > mariadb_dump-$(date +%Y-%m-%d).sql.gz
```

Approach 2: Filesystem Copy (permission fix needed after restoration)

```bash
docker run --rm -v home_mariadb_data:/source -v $(pwd):/backup alpine tar -cvf /backup/mariadb-backup.tar -C /source .
```


### Report

```
docker exec -it mariadb bash
mariadb -D homeassistant -u homeassistant -p
show tables;
```

See `config/scripts/ha_db_migration.py`. At the moment of migrations:

```
----------- Row Counts for sqlite -----------
  - event_types                       22 rows
  - event_data                       583 rows
  - events                       125,037 rows
  - recorder_runs                      3 rows
  - states_meta                      268 rows
  - state_attributes              20,234 rows
  - states                       873,725 rows
  - statistics_meta                   82 rows
  - statistics                   333,969 rows
  - statistics_runs                2,986 rows
  - statistics_short_term        210,695 rows
---------------------------------------------

----------- Row Counts for mysql ------------
  - event_types                       22 rows
  - event_data                       583 rows
  - events                       125,037 rows
  - recorder_runs                      3 rows
  - states_meta                      268 rows
  - state_attributes              20,234 rows
  - states                       873,725 rows
  - statistics_meta                   82 rows
  - statistics                   333,969 rows
  - statistics_runs                2,986 rows
  - statistics_short_term        210,695 rows
---------------------------------------------
```

### Configurations

```python
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
import time
import sys

SQLITE_DB_PATH = 'home-assistant_v2.db'
MARIADB_CONN_STR = "mysql+pymysql://homeassistant:mariadbpassword@localhost:3306/homeassistant?charset=utf8mb4"

CHUNK_SIZE = 50000
TABLES_TO_MIGRATE = [
    'event_types',
    'event_data',
    'events',
    'recorder_runs',
    # 'schema_changes',
    'states_meta',
    'state_attributes',
    'states',
    'statistics_meta',
    'statistics',
    'statistics_runs',
    'statistics_short_term',
]
```


### Script

```python
def get_db_engines():
    """Creates and returns SQLAlchemy engines for source and destination."""
    try:
        sqlite_engine = create_engine(f'sqlite:///{SQLITE_DB_PATH}')
        mariadb_engine = create_engine(MARIADB_CONN_STR)
        return sqlite_engine, mariadb_engine
    except Exception as e:
        print(f"❌ Error creating database engines: {e}")
        sys.exit(1)


def migrate_table(table_name, src_engine, dest_engine):
    """Migrates a single table from source to destination in chunks, with debugging printouts."""
    print(f"\nMigrating table: '{table_name}'...")
    start_time = time.time()
    total_rows = 0
    first_chunk = True # Flag to ensure we only print debug info once per table
    
    try:
        with dest_engine.connect() as connection:
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
            connection.execute(text(f"DELETE FROM {table_name};"))

        query = f'SELECT * FROM {table_name}'
        for chunk_df in pd.read_sql_query(query, src_engine, chunksize=CHUNK_SIZE):
            
            if first_chunk:
                source_sample = chunk_df.head(5)

            for col in chunk_df.columns:
                if col.endswith('_ts'):
                    chunk_df[col] = pd.to_numeric(chunk_df[col], errors='coerce')
                elif col in ['created', 'last_updated', 'time_fired', 'start', 'end']:
                    chunk_df[col] = pd.to_datetime(chunk_df[col], errors='coerce')

            if table_name == 'statistics_meta':
                if 'mean_type' not in chunk_df.columns:
                    chunk_df['mean_type'] = 0

            # --- DEBUG: Capture and print the processed data ---
            if False: # first_chunk:
                processed_sample = chunk_df.head(5)
                print("\n  --- DEBUG: Comparing source vs. processed data for the first 5 rows ---")
                print("  Source Data from SQLite:")
                print(source_sample)
                print("\n  Processed Data to be Injected into MariaDB:")
                print(processed_sample)
                print("  ----------------------------------------------------------------------\n")
                first_chunk = False # Set flag to false so this only runs once

            if chunk_df.empty:
                continue

            # --- Write to MariaDB ---
            chunk_df.to_sql(
                table_name,
                dest_engine,
                if_exists='append',
                index=False,
                chunksize=CHUNK_SIZE // 10
            )
            total_rows += len(chunk_df)
            print(f"  ... migrated {total_rows:,} rows", end='\r')

        end_time = time.time()
        with dest_engine.connect() as connection:
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        print(f"✅ Finished migrating table '{table_name}'. Migrated {total_rows:,} rows in {end_time - start_time:.2f} seconds.")

    except SQLAlchemyError as e:
        print(f"\n❌ An error occurred during migration of table '{table_name}': {e}")
    except Exception as e:
        print(f"\n❌ A critical error occurred: {e}")


def print_row_counts(engine, tables):
    """Connects to a database and prints the row count for each table."""
    print(f"\n--- Row Counts for {engine.name}---")
    with engine.connect() as connection:
        for table_name in tables:
            try:
                result = connection.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
                row_count = result.scalar()
                print(f"  - {table_name:<25} {row_count:>10,} rows")
            except Exception as e:
                print(f"  - {table_name}: Error counting rows - {e}")
    print("------------------------------------")


def main():
    sqlite_engine, mariadb_engine = get_db_engines()

    # print_row_counts(sqlite_engine, TABLES_TO_MIGRATE)
    print_row_counts(mariadb_engine, TABLES_TO_MIGRATE)
    
    # with mariadb_engine.connect() as connection:
    #     try:
    #         print("  -> Disabling foreign key checks...")
    #         connection.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
    #         for table in TABLES_TO_MIGRATE:
    #             migrate_table(table, sqlite_engine, mariadb_engine)
    #         print("\n🎉 Migration complete!")

    #     finally:
    #         print("  -> Re-enabling foreign key checks...")
    #         connection.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
    #         print("✅ Database integrity checks restored.")

    # print_row_counts(sqlite_engine, TABLES_TO_MIGRATE)
    # print_row_counts(mariadb_engine, TABLES_TO_MIGRATE)

if __name__ == "__main__":
    main()
```