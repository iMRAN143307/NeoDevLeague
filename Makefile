# Build, test, run and (on macOS) install the Carryover server.
CC      ?= cc
CFLAGS  ?= -O2 -Wall -Wextra -Wshadow -std=gnu11
LDLIBS   = -lsqlite3 -lpthread

LABEL   := com.neodevleague.carryover
DIR     := $(abspath .)
PORT    ?= 8787
PLIST   := $(HOME)/Library/LaunchAgents/$(LABEL).plist
UNAME   := $(shell uname -s)

.PHONY: all check-sqlite run test test-asan install uninstall restart status logs clean

all: check-sqlite carryover

# Stops the build with instructions if the SQLite headers/library are missing or too old.
check-sqlite:
	@printf '#include <sqlite3.h>\nint main(void){return sqlite3_libversion_number()<3024000;}\n' > .sqlite_check.c
	@$(CC) .sqlite_check.c -o .sqlite_check $(LDLIBS) >/dev/null 2>&1 || { rm -f .sqlite_check.c; \
	  echo "ERROR: cannot compile/link against SQLite (sqlite3.h or libsqlite3 missing)."; \
	  echo "  macOS:  xcode-select --install    Debian/Ubuntu:  sudo apt install libsqlite3-dev"; exit 1; }
	@./.sqlite_check || { rm -f .sqlite_check .sqlite_check.c; \
	  echo "ERROR: SQLite library is older than 3.24."; echo "  Install a newer one (e.g. brew install sqlite)."; exit 1; }
	@rm -f .sqlite_check .sqlite_check.c

carryover: server/carryover.c
	$(CC) $(CFLAGS) -o $@ $< $(LDLIBS)

run: all
	./carryover --db $(DIR)/carryover.db --port $(PORT) --web $(DIR)/web

test: all
	python3 tests/test_api.py

# Same tests against an AddressSanitizer + UndefinedBehaviorSanitizer build.
test-asan: check-sqlite
	$(CC) -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -Wall -Wextra -std=gnu11 \
	  -o carryover-asan server/carryover.c $(LDLIBS)
	CARRYOVER_BIN=$(DIR)/carryover-asan python3 tests/test_api.py

# macOS only: per-user LaunchAgent that starts at login and restarts if it dies.
install: all
ifneq ($(UNAME),Darwin)
	@echo "make install uses launchd and only works on macOS. Use 'make run' (or a systemd unit) elsewhere."; exit 1
endif
	@mkdir -p logs $(HOME)/Library/LaunchAgents
	@sed -e 's|@LABEL@|$(LABEL)|g' -e 's|@DIR@|$(DIR)|g' -e 's|@PORT@|$(PORT)|g' \
	  launchd.plist.in > $(PLIST)
	@plutil -lint $(PLIST) >/dev/null
	@launchctl bootout gui/$$(id -u)/$(LABEL) 2>/dev/null || true
	@for i in 1 2 3 4 5 6 7 8 9 10; do launchctl print gui/$$(id -u)/$(LABEL) >/dev/null 2>&1 || break; sleep 1; done
	launchctl bootstrap gui/$$(id -u) $(PLIST)
	launchctl enable gui/$$(id -u)/$(LABEL)
	@echo "Installed. Open http://127.0.0.1:$(PORT)"

uninstall:
	-launchctl bootout gui/$$(id -u)/$(LABEL)
	rm -f $(PLIST)

restart:
	launchctl kickstart -k gui/$$(id -u)/$(LABEL)

status:
	@launchctl print gui/$$(id -u)/$(LABEL) | grep -E 'state|pid|last exit' || echo "not loaded"

logs:
	tail -n 50 logs/carryover.log

clean:
	rm -f carryover carryover-asan .sqlite_check .sqlite_check.c
