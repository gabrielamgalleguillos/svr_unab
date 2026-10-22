# PyMySQL reemplaza a mysqlclient como driver de MySQL/MariaDB
# (mismo driver que se usa con el MariaDB de XAMPP).
import pymysql

pymysql.install_as_MySQLdb()
