"""Encrypted, ordered file blocks in a JSON envelope. Never spool plaintext."""
from contextlib import closing
import io
import json
from tempfile import TemporaryFile
from cryptography.fernet import InvalidToken
from db import Invalid, key

PREFIX = b'{"format":"learnflow-2","encrypted":"'
SEPARATOR = b'","parts":[\n'


def archive(t, cipher, data, count):
    handle = TemporaryFile()
    try:
        batch = key()
        data["file_batch"] = [batch, count]
        handle.write(PREFIX + cipher.encrypt(json.dumps(data).encode()) + SEPARATOR)
        cursor = t.conn.cursor(name="lf_media_export") if t.pg else t.conn.cursor()
        with closing(cursor):
            if t.pg:
                cursor.itersize = 2
            cursor.execute("SELECT * FROM files ORDER BY lid,kind")
            for index, row in enumerate(cursor):
                token = cipher.encrypt(json.dumps([batch, index, dict(row)]).encode())
                handle.write(b'"' + token + (b'",\n' if index+1 < count else b'"\n'))
        handle.write(b"]}")
        handle.seek(0)
        return handle
    except Exception:
        handle.close()
        raise


def unpack(stream, cipher):
    if isinstance(stream, str):
        stream = stream.encode()
    if isinstance(stream, bytes):
        stream = io.BytesIO(stream)
    if stream.read(len(PREFIX)) != PREFIX:
        stream.seek(0)
        legacy = stream.read(128 * 1024**2 + 1)
        if len(legacy) > 128 * 1024**2:
            raise Invalid()
        data = json.loads(cipher.decrypt(json.loads(legacy)["encrypted"]))
        if "file_batch" in data:
            raise Invalid()
        return data
    header = stream.readline(64 * 1024**2)
    if not header.endswith(SEPARATOR):
        raise Invalid()
    data = json.loads(cipher.decrypt(header[:-len(SEPARATOR)]))
    batch, count = data.pop("file_batch")
    if not isinstance(count, int) or count < 1:
        raise Invalid()

    def rows():
        for index in range(count):
            line = stream.readline(64 * 1024**2)
            suffix = b'",\n' if index+1 < count else b'"\n'
            if not line.startswith(b'"') or not line.endswith(suffix):
                raise Invalid()
            try:
                owner, position, row = json.loads(cipher.decrypt(line[1:-len(suffix)]))
            except (InvalidToken, ValueError, TypeError):
                raise Invalid() from None
            if (owner, position) != (batch, index):
                raise Invalid()
            yield row
        if stream.read(3) != b"]}":
            raise Invalid()

    data["files"] = rows()
    return data
