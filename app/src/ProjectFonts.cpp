// SPDX-License-Identifier: GPL-3.0-or-later
#include "ProjectFonts.h"

#include <QFontDatabase>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>

#include "PythonEngine.h"

namespace kimbim {

namespace {
QHash<QString, int>& registered() // path -> Qt's application font id (-1: refused)
{
    static QHash<QString, int> ids;
    return ids;
}
} // namespace

int registerFontFiles(const QStringList& paths, QStringList* failed)
{
    int added = 0;
    for (const QString& path : paths) {
        if (path.isEmpty() || registered().contains(path))
            continue;
        const int id = QFontDatabase::addApplicationFont(path);
        registered().insert(path, id);
        if (id < 0) {
            if (failed)
                failed->append(path);
            continue;
        }
        ++added;
    }
    return added;
}

int registerProjectFonts(QStringList* failed)
{
    QString error;
    const QJsonObject r = PythonEngine::instance().callJson("font_paths", {}, &error).object();
    QStringList paths;
    for (const auto& value : r.value("paths").toArray())
        paths.append(value.toString());
    return registerFontFiles(paths, failed);
}

} // namespace kimbim
