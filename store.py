from quiz_results import QuizResultsMixin
from account_links import AccountLinksMixin
from evidence import V151Mixin
from paths import PathMixin
from cohorts import CohortMixin
from insights import InsightMixin
from portfolio import PortfolioMixin
from reminders import Reminders
from records import RecordsMixin
from roles import StaffMixin
from cms_store import CMSMixin
from flow_store import FlowMixin
from judge_store import JudgeMixin
from study_store import StudyMixin
from core_store import CoreMixin
from lms_store import LmsMixin
from admin_store import AdminMixin
from db import Database


class Store(
    QuizResultsMixin,
    AccountLinksMixin,
    V151Mixin,
    PathMixin,
    CohortMixin,
    InsightMixin,
    PortfolioMixin,
    Reminders,
    StaffMixin,
    CMSMixin,
    RecordsMixin,
    FlowMixin,
    JudgeMixin,
    CoreMixin,
    StudyMixin,
    LmsMixin,
    AdminMixin,
    Database,
):
    pass
