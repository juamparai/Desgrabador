from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = collect_data_files('faster_whisper')
binaries = collect_dynamic_libs('faster_whisper')
