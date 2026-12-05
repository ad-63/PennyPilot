USE pennypilot;
DROP PROCEDURE IF EXISTS pp_add_col;
DELIMITER //
CREATE PROCEDURE pp_add_col(IN t VARCHAR(64), IN c VARCHAR(64), IN def VARCHAR(255))
BEGIN
 IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=t AND column_name=c) THEN
  SET @s=CONCAT('ALTER TABLE `',t,'` ADD COLUMN `',c,'` ',def);
  PREPARE st FROM @s; EXECUTE st; DEALLOCATE PREPARE st;
 END IF;
END//
DELIMITER ;
CALL pp_add_col('users','created_at','DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP');
CALL pp_add_col('users','avatar','VARCHAR(64) NULL');
CALL pp_add_col('users','last_login','DATETIME NULL');
DROP PROCEDURE pp_add_col;
