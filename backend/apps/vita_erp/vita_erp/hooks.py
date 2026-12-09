app_name = "vita_erp"
app_title = "Vita ERP"
app_publisher = "Novamed IT"
app_description = "Vita ERP v2 - modular monolith tren Frappe"
app_email = "it@novamed.vn"
app_license = "Proprietary"

# SPA /vita/... do trang www/vita phuc vu (giong cach nvm_web lam voi /nvm)
website_route_rules = [{"from_route": "/vita/<path:app_path>", "to_route": "vita"}]

# Module Registry nap cau hinh bat/tat vao cache sau migrate
doc_events = {
    "Vita Module Config": {
        "on_update": "vita_erp.vita_core.frappe_api.on_module_config_change",
        "on_trash": "vita_erp.vita_core.frappe_api.warm_module_cache",
    }
}

after_migrate = ["vita_erp.vita_core.frappe_api.warm_module_cache"]
