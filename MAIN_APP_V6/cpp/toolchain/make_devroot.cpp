// make_devroot: builds a private Qt5 dev root WITHOUT sudo, so CMake can find Qt5. It is a symlink farm of the extracted dev
// .debs (default ~/Downloads/tutorials/cpp_ui_devroot/prefix/usr, or $DEVROOT_SRC) in which every dangling link is re-pointed to the
// system runtime library / tool, plus the versioned libs, tool and plugin paths the Qt5 CMake config checks for.
// Nothing is installed system-wide.
//   g++ -std=c++17 toolchain/make_devroot.cpp -o toolchain/make_devroot && toolchain/make_devroot [DEST=./devroot]
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
    const char* home = std::getenv("HOME");
    fs::path src = std::getenv("DEVROOT_SRC") ? std::getenv("DEVROOT_SRC") : fs::path(home) / "Downloads/tutorials/cpp_ui_devroot/prefix/usr";
    fs::path dst = fs::absolute(argc > 1 ? argv[1] : "devroot");     // absolute: the links must not depend on the cwd
    if (!fs::is_directory(src)) { std::fprintf(stderr, "dev debs not found: %s\n", src.c_str()); return 1; }
    const std::vector<fs::path> sys_dirs = {"/usr/lib/x86_64-linux-gnu", "/usr/lib/qt5/bin", "/usr/bin"};
    fs::remove_all(dst);
    fs::create_directories(dst);
    int fixed = 0, dangling = 0;
    auto link = [&](const fs::path& to, const fs::path& at) {      // (re)create symlink `at` -> `to`
        std::error_code ec;
        fs::remove(at, ec);
        fs::create_directories(at.parent_path());
        fs::create_symlink(to, at);
    };
    for (auto it = fs::recursive_directory_iterator(src, fs::directory_options::skip_permission_denied); it != fs::recursive_directory_iterator(); ++it) {
        fs::path rel = fs::relative(it->path(), src), at = dst / rel;
        if (it->is_symlink()) {
            if (fs::exists(it->path())) { link(it->path(), at); continue; }          // like cp -s: point at the source
            fs::path name = fs::read_symlink(it->path()).filename();                  // dangling: find it on this machine
            bool ok = false;
            for (const auto& d : sys_dirs)
                if (fs::exists(d / name)) { link(d / name, at); fixed++; ok = true; break; }
            if (!ok) { link(it->path(), at); dangling++; }
        } else if (it->is_directory()) {
            fs::create_directories(at);
        } else {
            link(it->path(), at);
        }
    }
    const fs::path lib = dst / "lib/x86_64-linux-gnu", sysl = "/usr/lib/x86_64-linux-gnu";
    for (const char* n : {"Core", "Gui", "Widgets", "Network", "DBus", "Xml", "Test", "PrintSupport", "Sql", "Concurrent", "EglFSDeviceIntegration", "EglFsKmsSupport", "XcbQpa"}) {
        std::string f = std::string("libQt5") + n + ".so.5.15.3";                      // versioned libs the imported targets name
        if (fs::exists(sysl / f)) link(sysl / f, lib / f);
    }
    for (const fs::path& p : {dst / "lib/qt5/mkspecs/linux-g++", lib / "qt5/mkspecs/linux-g++"}) fs::create_directories(p);
    if (fs::is_directory(sysl / "qt5/plugins"))
        for (const fs::path& p : {dst / "lib/qt5/plugins", lib / "qt5/plugins"}) link(sysl / "qt5/plugins", p);
    // Qt tools the config checks for: moc / rcc are real (qtbase5-dev-tools), qmake is the system wrapper; there is no uic here
    // (the dashboard builds its UI in code) - the stub fails loudly if anything ever needs it.
    const fs::path qb = lib / "qt5/bin";
    fs::create_directories(qb);
    for (const char* t : {"moc", "rcc"}) link(fs::path("/usr/lib/qt5/bin") / t, qb / t);
    link("/usr/bin/qmake", qb / "qmake");
    fs::remove(qb / "uic");
    { std::ofstream u(qb / "uic"); u << "#!/bin/sh\necho \"uic is not installed here (the dashboard has no .ui files)\" >&2\nexit 1\n"; }
    fs::permissions(qb / "uic", fs::perms::owner_all | fs::perms::group_read | fs::perms::group_exec | fs::perms::others_read | fs::perms::others_exec);
    fs::create_directories(dst / "lib/qt5/bin");                                        // the config also looks in lib/qt5/bin
    for (const char* t : {"moc", "rcc", "qmake", "uic"}) link(qb / t, dst / "lib/qt5/bin" / t);
    std::printf("devroot: %s   re-pointed links: %d   still dangling: %d (docs/changelogs only)\n", dst.c_str(), fixed, dangling);
    return 0;
}
