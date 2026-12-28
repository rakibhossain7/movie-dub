// A real arm64 program as the app's entry point; a script there can make macOS ask for Rosetta.
#include <libgen.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
    char exe[4096], script[4200];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size)) return 1;
    snprintf(script, sizeof script, "%s/../Resources/launch.sh", dirname(exe));
    execl("/bin/sh", "sh", script, (char *)0);
    perror("Movie Dub");
    return 1;
}
