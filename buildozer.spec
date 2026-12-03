[app]
title = PMOC Professional Android Piloto
package.name = pmocprofessional
package.domain = br.pmoc
source.dir = .
source.include_exts = py,txt,png,jpg,kv
version = 0.1.0
requirements = python3,kivy,pillow,sqlite3,reportlab,openpyxl,et_xmlfile
orientation = landscape
fullscreen = 0
android.api = 35
android.minapi = 23
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True
[buildozer]
log_level = 2
warn_on_root = 1
