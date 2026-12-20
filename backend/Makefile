build-FrostWatchApiFunction:
	python -m pip install --no-cache-dir -r requirements-lambda.txt -t "$(ARTIFACTS_DIR)"
	python -c "import pathlib, shutil; src=pathlib.Path('app'); dst=pathlib.Path(r'$(ARTIFACTS_DIR)')/'app'; shutil.copytree(src,dst,dirs_exist_ok=True); [shutil.rmtree(p) for p in dst.rglob('__pycache__') if p.is_dir()]"
