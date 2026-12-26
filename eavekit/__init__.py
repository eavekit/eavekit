"""薄框架：把装上的插件接到宿主上。这个包不 import 任何宿主代码，可以整个搬到别的仓库。

宿主是具体的站点，负责登录、权限、数据库和设置，实现 Host 就行；功能都在插件里，一个插件自带接口、表和迁移。
"""

from .errors import KitError, Refuse
from .host import Host, Person
from .jobs import TaskState
from .kit import Broken, Kit, public
from .plugin import Command, Kind, Migration, Permission, Plugin, Setting, Shown, Task
from .protocol import CAPABILITIES, PROTOCOL, VERSION
from .sql import fit

on_sqlite = fit  # 老名字，照样能用

__all__ = [
    "CAPABILITIES", "PROTOCOL", "VERSION", "Broken", "Command", "Host", "Kind", "Kit", "KitError", "Migration", "Permission", "Person", "Plugin",
    "Refuse", "Setting", "Shown", "Task", "TaskState", "fit", "on_sqlite", "public",
]
