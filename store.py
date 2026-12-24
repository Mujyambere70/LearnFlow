from core_store import CoreMixin
from lms_store import LmsMixin
from admin_store import AdminMixin
from db import Database


class Store(CoreMixin, LmsMixin, AdminMixin, Database):
    pass
