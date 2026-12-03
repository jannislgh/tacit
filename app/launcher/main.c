/*
 * Nativer Starter fuer Tacit.app
 *
 * Warum? macOS zeigt das neue Design (Liquid Glass, neue Fenster-Ampel) nur fuer Programme,
 * die mit einem aktuellen SDK gebaut wurden. Das mitgelieferte Python ist mit einem aelteren SDK
 * gebaut. Dieser kleine Starter wird lokal mit dem installierten SDK kompiliert und laedt Python in
 * denselben Prozess. So bekommt das ganze Fenster das aktuelle Systemdesign. Ausserdem heisst die
 * App in den Berechtigungen dann "Tacit" statt "Terminal".
 *
 * Aufbau: <Projekt>/Tacit.app/Contents/MacOS/Tacit  ->  <Projekt>/.venv/bin/python -m app
 */
#include <Python.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void up(char *path, int levels) {
    for (int i = 0; i < levels; i++) {
        char *slash = strrchr(path, '/');
        if (slash) *slash = '\0';
    }
}

int main(int argc, char **argv) {
    char exe[PATH_MAX], raw[PATH_MAX];
    uint32_t size = sizeof(raw);
    if (_NSGetExecutablePath(raw, &size) != 0 || !realpath(raw, exe)) {
        fprintf(stderr, "Tacit: Pfad des Programms nicht ermittelbar\n");
        return 1;
    }
    char root[PATH_MAX];
    strncpy(root, exe, sizeof(root));
#ifdef TACIT_STANDALONE
    /* Release-App: Python und Code liegen im Bundle unter Contents/Resources */
    up(root, 2);  /* .../Tacit.app/Contents/MacOS/Tacit -> .../Tacit.app/Contents */
    char home[PATH_MAX], venv_python[PATH_MAX];
    snprintf(home, sizeof(home), "%s/Resources/python", root);
    snprintf(venv_python, sizeof(venv_python), "%s/bin/python3", home);
    strncat(root, "/Resources/tacit", sizeof(root) - strlen(root) - 1);
    if (chdir(root) != 0) {
        fprintf(stderr, "Tacit: Programmordner %s nicht gefunden\n", root);
        return 1;
    }
    setenv("TACIT_BUNDLE", "1", 1);
    setenv("TACIT_STANDALONE", "1", 1);
#else
    up(root, 4);  /* .../Tacit.app/Contents/MacOS/Tacit -> Projektordner */

    char venv_python[PATH_MAX];
    snprintf(venv_python, sizeof(venv_python), "%s/.venv/bin/python", root);
    if (chdir(root) != 0) {
        fprintf(stderr, "Tacit: Projektordner %s nicht gefunden\n", root);
        return 1;
    }
    setenv("TACIT_BUNDLE", "1", 1);
#endif

    PyStatus status;
    PyConfig config;
    PyConfig_InitPythonConfig(&config);
#ifdef TACIT_STANDALONE
    status = PyConfig_SetBytesString(&config, &config.home, home);
    if (PyStatus_Exception(status)) goto fail;
    config.write_bytecode = 0;  /* signiertes Bundle nicht veraendern */
#endif
    /* Als waere .venv/bin/python gestartet worden: so findet Python die virtuelle Umgebung */
    status = PyConfig_SetBytesString(&config, &config.program_name, venv_python);
    if (PyStatus_Exception(status)) goto fail;
    status = PyConfig_SetBytesString(&config, &config.executable, venv_python);
    if (PyStatus_Exception(status)) goto fail;

    char *args[] = {venv_python, "-m", "app"};
    status = PyConfig_SetBytesArgv(&config, 3, args);
    if (PyStatus_Exception(status)) goto fail;

    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) goto fail;
    PyConfig_Clear(&config);
    return Py_RunMain();

fail:
    PyConfig_Clear(&config);
    Py_ExitStatusException(status);
}
