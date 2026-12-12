# Build, install and manage the carryoverdata SQLite API service.
CC      ?= cc
CFLAGS  ?= -O2 -Wall -Wextra -std=gnu11
LDLIBS   = -lsqlite3

LABEL   := com.neodevleague.database
DIR     := $(abspath .)
PORT    ?= 8787
PLIST   := $(HOME)/Library/LaunchAgents/$(LABEL).plist
DOMAIN  := gui/$(shell id -u)

.PHONY: all check-sqlite install uninstall restart status logs new-key clean

all: check-sqlite database

# Stops the build with instructions if SQLite is not installed/usable.
check-sqlite:
	@command -v sqlite3 >/dev/null 2>&1 || { \
	  echo "ERROR: the sqlite3 command-line tool was not found."; \
	  echo "  Install it with:  xcode-select --install   (or: brew install sqlite)"; exit 1; }
	@printf '#include <sqlite3.h>\nint main(void){return sqlite3_libversion_number()<3024000;}\n' \
	  > .sqlite_check.c
	@$(CC) .sqlite_check.c -o .sqlite_check $(LDLIBS) >/dev/null 2>&1 || { rm -f .sqlite_check.c; \
	  echo "ERROR: cannot compile/link against SQLite (sqlite3.h or libsqlite3 missing)."; \
	  echo "  Install the Command Line Tools:  xcode-select --install"; exit 1; }
	@./.sqlite_check || { rm -f .sqlite_check .sqlite_check.c; \
	  echo "ERROR: SQLite library is older than 3.24 (UPSERT support needed)."; \
	  echo "  Install a newer one:  brew install sqlite"; exit 1; }
	@rm -f .sqlite_check .sqlite_check.c
	@echo "SQLite OK: $$(sqlite3 --version | cut -d' ' -f1)"

database: database.c
	$(CC) $(CFLAGS) -o $@ $< $(LDLIBS)

# Installs a per-user LaunchAgent: starts at login and restarts if it dies.
install: all
	@mkdir -p logs $(HOME)/Library/LaunchAgents
	@sed -e 's|@LABEL@|$(LABEL)|g' -e 's|@DIR@|$(DIR)|g' -e 's|@PORT@|$(PORT)|g' \
	  launchd.plist.in > $(PLIST)
	@plutil -lint $(PLIST) >/dev/null
	@launchctl bootout $(DOMAIN)/$(LABEL) 2>/dev/null || true
	@for i in 1 2 3 4 5 6 7 8 9 10; do launchctl print $(DOMAIN)/$(LABEL) >/dev/null 2>&1 || break; sleep 1; done
	launchctl bootstrap $(DOMAIN) $(PLIST)
	launchctl enable $(DOMAIN)/$(LABEL)
	@echo "Installed. Service listening on port $(PORT)"

uninstall:
	-launchctl bootout $(DOMAIN)/$(LABEL)
	rm -f $(PLIST)

restart:
	launchctl kickstart -k $(DOMAIN)/$(LABEL)

status:
	@launchctl print $(DOMAIN)/$(LABEL) | grep -E 'state|pid|last exit' || echo "not loaded"

logs:
	tail -n 50 logs/database.log

new-key: database
	./database --db $(DIR)/carryoverdata.db --new-key

clean:
	rm -f database
