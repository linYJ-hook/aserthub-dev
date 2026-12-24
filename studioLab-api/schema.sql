CREATE TABLE IF NOT EXISTS asset (
 id INT PRIMARY KEY AUTO_INCREMENT,
 kind VARCHAR(10) NOT NULL,
 ext VARCHAR(12) NOT NULL,
 revision CHAR(64) NOT NULL,
 digest CHAR(64) NOT NULL,
 visual CHAR(64),
 doc JSON NOT NULL,
 duration DOUBLE NULL,
 deleted DATETIME(6) NULL,
 state VARCHAR(20) NOT NULL DEFAULT 'ready',
 pending JSON NULL,
 touched TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 KEY visibility(deleted,kind,id), KEY visual_lookup(visual), KEY original_lookup(digest),
 KEY state_lookup(state,id)
) ENGINE=InnoDB AUTO_INCREMENT=100000 DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS asset_source (
 source_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,asset_id INT NOT NULL,
 revision CHAR(64) NOT NULL, storage_id INT NOT NULL,relative_path TEXT,
 original_filename TEXT NOT NULL,file_size BIGINT NOT NULL,sha256 CHAR(64) NOT NULL,
 modified_at DATETIME, status VARCHAR(20) NOT NULL, provenance JSON,
 FOREIGN KEY(asset_id) REFERENCES asset(id), KEY lookup_source(asset_id,revision,status,storage_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS asset_storage (
 id INT PRIMARY KEY,unc_root VARCHAR(1024) NOT NULL,mount_root VARCHAR(1024) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS changes (
 seq BIGINT PRIMARY KEY AUTO_INCREMENT,asset_id INT NOT NULL,action VARCHAR(48) NOT NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, KEY by_asset(asset_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
