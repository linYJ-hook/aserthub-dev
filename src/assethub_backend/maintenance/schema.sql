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
 KEY source_path(storage_id,relative_path(180),status), KEY source_digest(sha256,storage_id,status),
 FOREIGN KEY(asset_id) REFERENCES asset(id), KEY lookup_source(asset_id,revision,status,storage_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS asset_storage (
 id INT PRIMARY KEY,unc_root VARCHAR(1024) NOT NULL,mount_root VARCHAR(1024) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS changes (
 seq BIGINT PRIMARY KEY AUTO_INCREMENT,asset_id INT NOT NULL,action VARCHAR(48) NOT NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, KEY by_asset(asset_id), KEY change_action(action,seq)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS asset_search (
 asset_id INT PRIMARY KEY, kind VARCHAR(10) NOT NULL, duration DOUBLE,
 orientation VARCHAR(16), keywords MEDIUMTEXT, web_keywords MEDIUMTEXT,
 live_key VARCHAR(128), KEY by_kind(kind,asset_id), KEY by_duration(duration,asset_id),
 KEY by_live(live_key,kind), FOREIGN KEY(asset_id) REFERENCES asset(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
CREATE TABLE IF NOT EXISTS asset_shot (
 asset_id INT, frame_no INT, seconds DOUBLE, products INT NOT NULL,
 PRIMARY KEY(asset_id,frame_no), FOREIGN KEY(asset_id) REFERENCES asset_search(asset_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS asset_object (
 asset_id INT, frame_no INT, ordinal INT, person INT, attrs JSON NOT NULL,
 PRIMARY KEY(asset_id,frame_no,ordinal), FOREIGN KEY(asset_id) REFERENCES asset_search(asset_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS asset_tag (
 asset_id INT NOT NULL, frame_no INT NOT NULL, scope VARCHAR(12) NOT NULL,
 label VARCHAR(64) NOT NULL, val TEXT NOT NULL,
 KEY lookup_tag(scope,label,val(128),asset_id,frame_no), KEY by_frame(asset_id,frame_no,scope,label),
 FOREIGN KEY(asset_id) REFERENCES asset_search(asset_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
