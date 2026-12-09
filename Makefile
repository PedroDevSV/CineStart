# CineStart · atajos (Linux/macOS). En Windows: .\arrancar.ps1 (ver README).
LOCAL = docker compose -f environment/docker-compose.yml -f environment/docker-compose.local.yml
PY ?= python

.PHONY: help up demo nube parar reset logs estado admin simular pruebas lint reentrenar

help:          ## Lista los comandos
	@grep -E '^[a-z]+:.*##' Makefile | sed 's/:.*## /\t/'

up:            ## Levanta todo en modo local (Postgres y Mongo en contenedores)
	./arrancar.sh local

demo:          ## Modo local + admin «admin» + 40 usuarios simulados para el panel
	./arrancar.sh local --demo

nube:          ## Levanta web + API contra Neon y Atlas (environment/.env)
	./arrancar.sh nube

parar:         ## Para los contenedores (conserva los datos)
	./arrancar.sh parar

reset:         ## Para y borra los datos locales
	./arrancar.sh reset

logs:          ## Sigue los logs de la API
	$(LOCAL) logs -f api

estado:        ## Estado de los contenedores y /salud
	$(LOCAL) ps
	@curl -s http://localhost:8000/salud; echo

admin:         ## Crea o promueve un admin: make admin ALIAS=tu_alias
	$(LOCAL) exec api python herramientas/crear_admin.py --alias $(ALIAS)

simular:       ## Añade usuarios simulados: make simular N=40
	$(LOCAL) exec api python herramientas/simular_uso.py --usuarios $(or $(N),40)

pruebas:       ## Pruebas del motor (la de la API necesita Postgres: ver README)
	cd src/models && $(PY) prueba_motor.py ../artefactos

lint:          ## ruff sobre el código Python
	ruff check src scripts

reentrenar:    ## Reentrena y compara: make reentrenar CSV=ruta.csv VERSION=content-v1.1 [APLICAR=1]
	$(PY) scripts/reentrenar.py --csv $(CSV) --version $(VERSION) $(if $(APLICAR),--aplicar,)
