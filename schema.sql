-- FRESH INSTALL ONLY. Never run on a database that already has data; use migrations/ instead.
CREATE DATABASE IF NOT EXISTS pennypilot CHARACTER SET utf8mb4;
USE pennypilot;

CREATE TABLE users(
 id INT AUTO_INCREMENT PRIMARY KEY,
 name VARCHAR(80) NOT NULL,
 email VARCHAR(120) NOT NULL UNIQUE,
 password_hash VARCHAR(255) NOT NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 avatar VARCHAR(64) NULL,
 last_login DATETIME NULL,
 tour_done TINYINT(1) NOT NULL DEFAULT 1,
 last_version VARCHAR(16) NULL
);
CREATE TABLE settings(
 user_id INT PRIMARY KEY,
 currency VARCHAR(8) NOT NULL DEFAULT 'Rs.',
 date_format VARCHAR(12) NOT NULL DEFAULT 'YYYY-MM-DD' CHECK (date_format IN ('YYYY-MM-DD','DD/MM/YYYY','MM/DD/YYYY')),
 theme VARCHAR(5) NOT NULL DEFAULT 'dark' CHECK (theme IN ('dark','light')),
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE payment_methods(
 id INT AUTO_INCREMENT PRIMARY KEY,
 name VARCHAR(40) NOT NULL UNIQUE
);
CREATE TABLE expense_categories(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 name VARCHAR(60) NOT NULL,
 color CHAR(7) NOT NULL DEFAULT '#6366f1',
 icon VARCHAR(8) NOT NULL DEFAULT '💸',
 archived TINYINT(1) NOT NULL DEFAULT 0,
 UNIQUE(user_id,name),
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE income_categories(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 name VARCHAR(60) NOT NULL,
 color CHAR(7) NOT NULL DEFAULT '#10b981',
 icon VARCHAR(8) NOT NULL DEFAULT '💰',
 archived TINYINT(1) NOT NULL DEFAULT 0,
 UNIQUE(user_id,name),
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE expenses(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 title VARCHAR(120) NOT NULL,
 amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
 category_id INT NOT NULL,
 expense_date DATE NOT NULL,
 expense_time TIME NULL,
 payment_method_id INT NOT NULL,
 note VARCHAR(500) NULL,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 FOREIGN KEY(category_id) REFERENCES expense_categories(id) ON DELETE RESTRICT,
 FOREIGN KEY(payment_method_id) REFERENCES payment_methods(id),
 INDEX idx_exp_user_date(user_id,expense_date),
 INDEX idx_exp_cat(category_id),
 INDEX idx_exp_title(title)
);
CREATE TABLE income(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 title VARCHAR(120) NOT NULL,
 amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
 category_id INT NOT NULL,
 income_date DATE NOT NULL,
 payment_method_id INT NOT NULL,
 note VARCHAR(500) NULL,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 FOREIGN KEY(category_id) REFERENCES income_categories(id) ON DELETE RESTRICT,
 FOREIGN KEY(payment_method_id) REFERENCES payment_methods(id),
 INDEX idx_inc_user_date(user_id,income_date),
 INDEX idx_inc_cat(category_id)
);

CREATE TABLE IF NOT EXISTS notifications(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 kind VARCHAR(16) NOT NULL,
 title VARCHAR(120) NOT NULL,
 body VARCHAR(300) NULL,
 is_read TINYINT(1) NOT NULL DEFAULT 0,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 INDEX idx_notif_user(user_id,is_read,created_at)
);
CREATE TABLE IF NOT EXISTS feedback(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL UNIQUE,
 rating TINYINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
 kind VARCHAR(10) NOT NULL DEFAULT 'feedback' CHECK (kind IN ('feedback','feature','bug')),
 message VARCHAR(1000) NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS user_sessions(
 id INT AUTO_INCREMENT PRIMARY KEY,
 user_id INT NOT NULL,
 token_hash CHAR(64) NOT NULL UNIQUE,
 ip VARCHAR(45) NULL,
 user_agent VARCHAR(200) NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 last_seen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 revoked TINYINT(1) NOT NULL DEFAULT 0,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 INDEX idx_sess_user(user_id,revoked)
);

CREATE VIEW v_monthly AS
SELECT user_id, m AS month, SUM(inc) AS income, SUM(exp) AS expense
FROM (
 SELECT user_id, DATE_FORMAT(income_date,'%Y-%m') AS m, amount AS inc, 0 AS exp FROM income
 UNION ALL
 SELECT user_id, DATE_FORMAT(expense_date,'%Y-%m'), 0, amount FROM expenses
) t GROUP BY user_id, m;

DELIMITER //
CREATE TRIGGER trg_exp_active BEFORE INSERT ON expenses FOR EACH ROW
BEGIN
 IF (SELECT archived FROM expense_categories WHERE id=NEW.category_id)=1 THEN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Category is archived';
 END IF;
END//
DELIMITER ;

INSERT INTO users(id,name,email,password_hash) VALUES (1,'Mr. Ram','ram@example.com','!');
INSERT INTO settings(user_id) VALUES (1);
INSERT INTO payment_methods(name) VALUES ('Cash'),('Bank'),('E-wallet'),('Card');
INSERT INTO expense_categories(user_id,name,color,icon) VALUES
(1,'Food','#f97316','🍜'),(1,'Rent','#6366f1','🏠'),(1,'Transportation','#06b6d4','🚌'),
(1,'Medicine','#ef4444','💊'),(1,'Gym and Fitness','#22c55e','🏋️'),(1,'Education','#a855f7','📚'),
(1,'Shopping','#ec4899','🛍️'),(1,'Entertainment','#eab308','🎬'),(1,'Utilities','#14b8a6','💡'),
(1,'Internet','#3b82f6','🌐'),(1,'Travel','#f43f5e','✈️'),(1,'Miscellaneous','#64748b','📦');
INSERT INTO income_categories(user_id,name,color,icon) VALUES
(1,'Salary','#10b981','💼'),(1,'Allowance','#84cc16','🎒'),(1,'Freelance','#0ea5e9','💻'),
(1,'Business','#f59e0b','🏪'),(1,'Investments','#8b5cf6','📈'),(1,'Gifts','#ec4899','🎁'),(1,'Other income','#64748b','💰');
