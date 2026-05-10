import clickhouse_connect

CLIENT_HOST = "localhost"
CLIENT_PORT = 8123
CLIENT_DB = "infobel"


def get_client():
    return clickhouse_connect.get_client(
        host=CLIENT_HOST, port=CLIENT_PORT, database=CLIENT_DB
    )
