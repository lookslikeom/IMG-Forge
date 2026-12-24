# Maps Tracker’s HTTP paths and their project keys or task numbers to Django views.

from django.urls import path

from tracker.views import project_tasks, task_detail


urlpatterns = [
    path("projects/<str:project_key>/tasks/", project_tasks, name="task-create"),
    path("tasks/<str:project_key>-<int:number>/", task_detail, name="task-detail"),
]
