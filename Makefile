GO_DIR := HzTechGoBackService
.PHONY: run build build-windows test check migrate seed collector-setup collector-doctor workbuddy-setup
run:
	cd $(GO_DIR) && go run .
migrate:
	cd $(GO_DIR) && go run . -migrate
seed:
	cd $(GO_DIR) && go run . -seed-samples
build:
	cd $(GO_DIR) && go build -o bin/autoMoney .
# Windows exe (pure Go, no CGO). Packaging with Python/ffmpeg runtime is phase 2.
build-windows:
	cd $(GO_DIR) && CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -o bin/autoMoney.exe .
test:
	cd $(GO_DIR) && go test ./...
check:
	cd $(GO_DIR) && go test ./... && go vet ./... && GOOS=windows CGO_ENABLED=0 go vet ./...
	.venv/bin/python -m unittest discover -s scripts -p 'test_*.py'
	node --check HxTechPages/assets/app.js
	node --check HxTechPages/assets/wechat-search.js
	node --check HxTechPages/assets/local-ai.js
	node --check HxTechPages/assets/workbuddy-connection.js
	node --check HxTechPages/assets/cart.js
	node --check HxTechPages/assets/production.js
	node --check HxTechPages/assets/scene.js
	node --check HxTechPages/assets/scene-batch.js
	node --check HxTechPages/assets/scene-production.js
	node --check HxTechPages/assets/copyvariant.js
	node --check HxTechPages/assets/production-state.js
	node --test scripts/test_frontend.cjs scripts/test_production_state.cjs scripts/test_scene_batch.cjs scripts/test_photo_batch.cjs
collector-setup:
	test -x .venv/bin/python || uv venv --python 3.12 .venv
	uv pip install --python .venv/bin/python -r scripts/collector-requirements.txt
# Full WorkBuddy CLI for this checkout (the WorkBuddy app's Lite entry cannot read its login).
workbuddy-setup:
	mkdir -p .local/runtime/workbuddy
	test -f .local/runtime/workbuddy/package.json || printf '{"name":"automoney-workbuddy-runtime","private":true}\n' > .local/runtime/workbuddy/package.json
	cd .local/runtime/workbuddy && npm install --no-audit --no-fund --ignore-scripts @tencent-ai/codebuddy-code@2.184.0
collector-doctor:
	.venv/bin/python scripts/douyin_collector.py --mode doctor

.PHONY: service-install service-stop service-status service-uninstall
service-install: build
	python3 scripts/local_service.py install
service-stop:
	python3 scripts/local_service.py stop
service-status:
	python3 scripts/local_service.py status
service-uninstall:
	python3 scripts/local_service.py uninstall

.PHONY: yuanbao-browser-setup
yuanbao-browser-setup:
	@if [ -x .venv/bin/python ]; then .venv/bin/python -m playwright install chromium; \
	elif [ -x .venv/Scripts/python.exe ]; then .venv/Scripts/python.exe -m playwright install chromium; \
	else echo "missing .venv python; create venv first"; exit 1; fi
