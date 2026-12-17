from django.urls import path
from .views import CreateSampleTypeView, GetSampleTypesView, EditSampleTypesView, DeleteSampleTypeView
from .views import (
    CreateProcessCategoryView,
    GetProcessCategoriesView,
    EditProcessCategoriesView,
    DeleteProcessCategoryView,
)
from .views import (
    CreateProcessRecipeView,
    GetProcessRecipesView,
    EditProcessRecipesView,
    EditProcessRecipeView,
    DeleteProcessRecipeView,
)
from .views import (
    GetToolsView,
    CreateToolView,
    EditToolsView,
    DeleteToolView,
    GetOperatorsView,
    CreateOperatorView,
    EditOperatorsView,
    DeleteOperatorView,
)
from .views import CreateQualificationView, DeleteQualificationView, GetActiveResourcesView
from .services import (
    CreateInternalBackupView,
    BackupStatusView,
    RestoreBackupView,
    CreateExternalBackupView,
    ExternalBackupView,
    GetBackupEventLog,
    ClearBackupEventLog,
)

urlpatterns = [
    path("create-sampletype", CreateSampleTypeView.as_view()),
    path("get-sampletypes", GetSampleTypesView.as_view()),
    path("edit-sampletypes", EditSampleTypesView.as_view()),
    path("delete-sampletype", DeleteSampleTypeView.as_view()),
    path("create-processcategory", CreateProcessCategoryView.as_view()),
    path("get-processcategories", GetProcessCategoriesView.as_view()),
    path("edit-processcategories", EditProcessCategoriesView.as_view()),
    path("delete-processcategory", DeleteProcessCategoryView.as_view()),
    path("create-processrecipe", CreateProcessRecipeView.as_view()),
    path("get-processrecipes", GetProcessRecipesView.as_view()),
    path("edit-processrecipes", EditProcessRecipesView.as_view()),
    path("edit-processrecipe", EditProcessRecipeView.as_view()),
    path("delete-processrecipe", DeleteProcessRecipeView.as_view()),
    path("get-tools", GetToolsView.as_view()),
    path("create-tool", CreateToolView.as_view()),
    path("edit-tools", EditToolsView.as_view()),
    path("delete-tool", DeleteToolView.as_view()),
    path("get-operators", GetOperatorsView.as_view()),
    path("create-operator", CreateOperatorView.as_view()),
    path("edit-operators", EditOperatorsView.as_view()),
    path("delete-operator", DeleteOperatorView.as_view()),
    path("add-qualification", CreateQualificationView.as_view()),
    path("delete-qualification", DeleteQualificationView.as_view()),
    path("get-active-resources", GetActiveResourcesView.as_view()),
    path("get-resources-backup-status", BackupStatusView.as_view()),
    path("create-resources-internal-backup", CreateInternalBackupView.as_view()),
    path("create-resources-external-backup", CreateExternalBackupView.as_view()),
    path("download-resources-external-backup", ExternalBackupView.as_view()),
    path("upload-resources-external-backup", ExternalBackupView.as_view()),
    path("restore-resources-backup", RestoreBackupView.as_view()),
    path("get-resources-backup-event-log-data", GetBackupEventLog.as_view()),
    path("clear-resources-backup-event-log-data", ClearBackupEventLog.as_view()),
]
