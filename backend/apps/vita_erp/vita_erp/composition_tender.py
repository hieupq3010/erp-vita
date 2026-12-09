"""Adapter composition root cho Thầu: liên kết gói thầu với Deal/Khách và Việc con.

`tender_kanban` không import `projects`; file này (ngoài `modules/`) nối hai module qua Port.
"""

from __future__ import annotations

from typing import Any


class ProjectsWorkItems:
    """WorkItemPort trên dịch vụ Việc của mod_projects (service tự kiểm quyền `create`)."""

    def create_work_item(
        self, title: str, assignee: str, due_date: str, link_doctype: str, link_name: str
    ) -> str:
        from vita_erp.modules.projects.services import project_service

        r = project_service.create_item(
            "",
            title,
            assignee=assignee,
            due_date=due_date,
            link_doctype=link_doctype,
            link_name=link_name,
        )
        return str(r["name"])


def work_item_port() -> ProjectsWorkItems:
    return ProjectsWorkItems()


def tender_link_port() -> Any:
    from vita_erp.modules.tender_kanban.services.package_service import tender_link_port as f

    return f()
