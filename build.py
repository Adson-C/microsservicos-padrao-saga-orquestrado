import os
import subprocess
import sys
import threading

# Nome fixo do projeto no Docker Compose. Todos os containers criados por este
# script recebem o label com.docker.compose.project=<PROJECT_NAME>, o que
# permite mexer SOMENTE neles, sem afetar outros projetos da máquina.
PROJECT_NAME = "saga-orquestrado"
COMPOSE = "docker-compose -p {}".format(PROJECT_NAME)

# JDK usado SOMENTE pelos builds deste script. O JAVA_HOME do sistema não é
# alterado: o valor abaixo vai apenas numa cópia do ambiente passada ao gradlew.
# Para usar outro caminho, defina a variável SAGA_JAVA_HOME antes de rodar.
JAVA_17_HOME = os.environ.get("SAGA_JAVA_HOME", r"C:\Program Files\Java\jdk-17")

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
GRADLEW = "gradlew.bat" if os.name == "nt" else "./gradlew"

APPLICATIONS = [
    "order-service",
    "orchestrator-service",
    "product-validation-service",
    "payment-service",
    "inventory-service",
]

# container_name definidos no docker-compose.yml. Usados como fallback para
# remover containers criados antes com outro nome de projeto.
PROJECT_CONTAINERS = [
    "order-db",
    "product-db",
    "paymenty-db",
    "inventory-db",
    "kafka",
    "redpanda",
] + APPLICATIONS

build_results = {}


def run(command, **kwargs):
    return subprocess.run(command, shell=True, cwd=kwargs.pop("cwd", ROOT_DIR), **kwargs)


def output_lines(command):
    result = run(command, capture_output=True, text=True)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def build_env():
    env = os.environ.copy()
    if os.path.isdir(JAVA_17_HOME):
        env["JAVA_HOME"] = JAVA_17_HOME
    else:
        print("WARNING: JDK 17 not found at '{}'. Using current JAVA_HOME. "
              "Set SAGA_JAVA_HOME to the JDK 17 path.".format(JAVA_17_HOME))
    return env


def build_application(app, env):
    print("Building application {}".format(app))
    result = run("{} clean build -x test".format(GRADLEW),
                 cwd=os.path.join(ROOT_DIR, app), env=env)
    build_results[app] = result.returncode
    status = "finished building!" if result.returncode == 0 else "FAILED to build!"
    print("Application {} {}".format(app, status))


def build_all_applications():
    print("Starting to build applications!")
    env = build_env()
    threads = [threading.Thread(target=build_application, args=(app, env))
               for app in APPLICATIONS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    failed = [app for app in APPLICATIONS if build_results.get(app) != 0]
    if failed:
        print("Build failed for: {}. Docker was not touched.".format(", ".join(failed)))
        sys.exit(1)


def remove_remaining_containers():
    print("Removing containers of project '{}'.".format(PROJECT_NAME))
    # Sem -v e sem --rmi: volumes e imagens são preservados.
    run("{} down --remove-orphans".format(COMPOSE))

    ids = set(output_lines(
        'docker ps -aq --filter "label=com.docker.compose.project={}"'.format(PROJECT_NAME)))
    for name in PROJECT_CONTAINERS:
        ids.update(output_lines(
            'docker ps -aq --filter "name=^/{}$"'.format(name)))

    if ids:
        print("There are still {} project containers created: {}".format(len(ids), sorted(ids)))
        run("docker rm -f {}".format(" ".join(sorted(ids))))


def docker_compose_up():
    print("Running containers!")
    result = run("{} up --build -d".format(COMPOSE))
    if result.returncode != 0:
        print("docker-compose up FAILED.")
        sys.exit(result.returncode)
    print("Pipeline finished!")


if __name__ == "__main__":
    print("Pipeline started!")
    build_all_applications()
    remove_remaining_containers()
    docker_compose_up()
