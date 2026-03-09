-- 统一当前库及所有表的字符集与排序规则，消除 1267 Illegal mix of collations 错误
-- 用法：先 USE your_database; 再执行本脚本，或: mysql -u user -p your_database < scripts/fix_mysql_collation.sql

SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 数据库默认
ALTER DATABASE DATABASE() CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 为每个表转换（需在存储过程中动态生成并执行，或逐表手写）
-- 下面用存储过程遍历当前库中所有表并执行 CONVERT

DELIMITER $$

DROP PROCEDURE IF EXISTS convert_tables_collation$$

CREATE PROCEDURE convert_tables_collation()
BEGIN
  DECLARE done INT DEFAULT FALSE;
  DECLARE tname VARCHAR(255);
  DECLARE cur CURSOR FOR
    SELECT TABLE_NAME
    FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_TYPE = 'BASE TABLE';
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET done = TRUE;

  OPEN cur;

  read_loop: LOOP
    FETCH cur INTO tname;
    IF done THEN
      LEAVE read_loop;
    END IF;
    SET @sql = CONCAT(
      'ALTER TABLE `', tname,
      '` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'
    );
    PREPARE stmt FROM @sql;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END LOOP;

  CLOSE cur;
END$$

DELIMITER ;

CALL convert_tables_collation();
DROP PROCEDURE IF EXISTS convert_tables_collation;
