from judge_store import JudgeMixin
from study_store import StudyMixin
from core_store import CoreMixin
from lms_store import LmsMixin
from admin_store import AdminMixin
from db import Database


class Store(JudgeMixin, CoreMixin, StudyMixin, LmsMixin, AdminMixin, Database):
    pass
