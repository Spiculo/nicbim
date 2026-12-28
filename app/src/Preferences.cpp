// SPDX-License-Identifier: GPL-3.0-or-later
#include "Preferences.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSaveFile>
#include <QStandardPaths>

#include <utility>

namespace kimbim {

namespace {
const QStringList kViews{QStringLiteral("tab"), QStringLiteral("window")};
const QStringList kOpenIfc{QStringLiteral("make_nic"), QStringLiteral("edit_ifc")};
const QStringList kNewSchema{QStringLiteral("IFC4"), QStringLiteral("IFC4X3")};
const QStringList kAutoVersion{QStringLiteral("off"), QStringLiteral("saves"), QStringLiteral("minutes")};
const QStringList kLanguages{QStringLiteral("auto"), QStringLiteral("en"), QStringLiteral("es")};
const QStringList kThemes{QStringLiteral("system"), QStringLiteral("light"), QStringLiteral("dark")};
const QStringList kPullModes{QStringLiteral("refuse"), QStringLiteral("merge"), QStringLiteral("force_remote"),
                              QStringLiteral("force_local")};
const QStringList kUpdateChannels{QStringLiteral("off"), QStringLiteral("stable"), QStringLiteral("beta")};

QString oneOf(const QJsonValue& v, const QStringList& allowed)
{
    const QString s = v.toString();
    return allowed.contains(s) ? s : allowed.first();
}

// The values each preference with a fixed list takes, and the range of the numbers (D390).
const QHash<QString, QStringList>& choicesOf()
{
    static const QHash<QString, QStringList> table{
        {"language", kLanguages}, {"theme", kThemes}, {"new_views", kViews}, {"open_ifc", kOpenIfc},
        {"new_project_schema", kNewSchema}, {"auto_version", kAutoVersion}, {"drawing_hlr", {"exact", "poly"}},
        {"scroll_navigation", {"auto", "zoom", "pan", "precision"}}, {"tracker", {"always", "typing", "off"}},
        {"angle_mode", {"absolute", "relative", "bearing"}}, {"typed_length_unit", {"metres", "project"}},
        {"select_similar_scope", {"class_predefined", "type", "class"}},
        {"box_selection", {"direction", "partial", "entire"}}, {"merge_props", {"keep", "refuse"}},
        {"assistant_provider", {"anthropic", "openai"}}, {"git_pull_diverged", kPullModes},
        {"update_channel", kUpdateChannels}};
    return table;
}

const QHash<QString, std::pair<double, double>>& rangeOf()
{
    static const QHash<QString, std::pair<double, double>> table{
        {"auto_version_every", {1, 10000}}, {"recovery_minutes", {0, 1440}}, {"large_ifc_mb", {0, 100000}},
        {"drawing_timeout", {0, 86400}}, {"field_of_view", {5, 120}}, {"underlay_opacity", {0.05, 1}},
        {"git_fetch_minutes", {0, 1440}}};
    return table;
}

const QStringList kPrivate{"author_name", "author_email", "http_proxy"}; // a proxy address may hold a password
const QStringList kNotForAgents{"recent"}; // the app's own memory, not a preference
} // namespace

bool Preferences::isSensitive(const QString& key)
{
    static const QStringList keys{"plugin_folder", "assistant_base_url", "assistant_provider", "http_proxy",
        "git_server_url", "git_push_after_save", "git_pull_diverged"};
    return keys.contains(key);
}

QString Preferences::refusal(const QString& key, const QJsonValue& value)
{
    const QJsonObject all = defaults();
    if (!all.contains(key) || kNotForAgents.contains(key))
        return QStringLiteral("unknown preference %1").arg(key);
    const QJsonValue standard = all.value(key);
    if (value.type() != standard.type())
        return QStringLiteral("%1 takes %2").arg(key, standard.isBool() ? QStringLiteral("true or false")
            : standard.isDouble() ? QStringLiteral("a number") : standard.isArray() ? QStringLiteral("a list of texts")
                                                                                  : QStringLiteral("a text"));
    if (const auto it = choicesOf().constFind(key); it != choicesOf().constEnd() && !it->contains(value.toString()))
        return QStringLiteral("%1 is one of: %2").arg(key, it->join(QStringLiteral(", ")));
    if (const auto it = rangeOf().constFind(key);
        it != rangeOf().constEnd() && (value.toDouble() < it->first || value.toDouble() > it->second))
        return QStringLiteral("%1 goes from %2 to %3").arg(key).arg(it->first).arg(it->second);
    for (const QJsonValue& v : value.toArray())
        if (!v.isString())
            return QStringLiteral("%1 takes a list of texts").arg(key);
    return {};
}

QJsonArray Preferences::listed() const
{
    QJsonArray out;
    const QJsonObject all = defaults();
    for (auto it = all.begin(); it != all.end(); ++it) {
        const QString key = it.key();
        if (kNotForAgents.contains(key))
            continue;
        QJsonObject row{{"key", key}};
        if (kPrivate.contains(key)) {
            row.insert("private", true);
        } else {
            row.insert("value", value(key));
            row.insert("default", it.value());
        }
        if (choicesOf().contains(key))
            row.insert("choices", QJsonArray::fromStringList(choicesOf().value(key)));
        if (rangeOf().contains(key)) {
            row.insert("min", rangeOf().value(key).first);
            row.insert("max", rangeOf().value(key).second);
        }
        out.append(row);
    }
    return out;
}

Preferences::Preferences(const QString& path)
    : m_path(path)
{
}

QString Preferences::defaultPath()
{
    return QDir(QStandardPaths::writableLocation(QStandardPaths::AppConfigLocation)).filePath(QStringLiteral("preferences.json"));
}

QJsonObject Preferences::defaults()
{
    const QString docs = QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
    return {
        {"language", "auto"},
        {"theme", "system"},
        {"templates_folder", QDir(docs).filePath(QStringLiteral("NicBim Templates"))},
        {"default_project_folder", docs},
        {"backup_folder", ""},
        {"cache_folder", ""},
        {"plugin_folder", ""},
        {"author_name", ""},
        {"author_email", ""},
        {"new_views", "tab"},
        {"open_ifc", "make_nic"},
        {"new_project_schema", "IFC4"},
        {"auto_version", "off"},
        {"auto_version_every", 10},
        {"recovery_minutes", 5},
        {"true_line_weights", false},
        {"large_ifc_mb", 5},
        {"ask_import_status", true},
        {"drawing_timeout", 300},
        {"drawing_hlr", "exact"},
        {"scroll_navigation", "auto"},
        {"tracker", "always"},
        {"angle_mode", "absolute"},
        {"typed_length_unit", "metres"},
        {"tab_annotations", true},
        {"pinned_panels", QJsonArray()},
        {"toolbar_tools", QJsonArray::fromStringList(defaultToolbar())}, // D407: shown on the left, in order
        {"panels_shrink_first", false},
        {"field_of_view", 45.0},
        {"north_arrow", true},
        {"mesh_vertex_snaps", false},
        {"grid_show", true},  // D98: the construction grid in plans
        {"grid_snap", false}, // D98: free points snap to it
        {"keep_rectangles_rectangular", false},
        {"underlay_opacity", 0.5},
        {"underlay_greyscale", false},
        {"underlay_tint", ""},
        {"underlay_layer_per_file", false},
        {"title_bar_levels", true},
        {"title_bar_cut", true},
        {"title_bar_versions", true},
        {"select_similar_scope", "class_predefined"},
        {"box_selection", "direction"},
        {"split_join", true},
        {"merge_props", "keep"},
        {"assistant_provider", "anthropic"},
        {"assistant_model", "claude-sonnet-4-5"},
        {"assistant_base_url", ""},
        {"git_server_url", ""},
        {"git_remote_name", "origin"},
        {"git_username", "token"},
        {"git_fetch_on_open", false},
        {"git_fetch_minutes", 0},
        {"git_push_after_save", false},
        {"git_pull_diverged", "refuse"},
        {"git_push_tags", true},
        {"http_proxy", ""},
        {"update_channel", "off"},
        {"console_on_startup", false},
        {"recent", QJsonArray()},
    };
}

bool Preferences::load()
{
    m_data = {};
    if (m_path.isEmpty() || !QFile::exists(m_path))
        return true;
    QFile f(m_path);
    if (!f.open(QIODevice::ReadOnly))
        return false;
    QJsonParseError error;
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &error);
    f.close();
    if (error.error != QJsonParseError::NoError || !doc.isObject()) {
        QFile::remove(m_path + QStringLiteral(".bad"));
        QFile::rename(m_path, m_path + QStringLiteral(".bad")); // kept for inspection
        return false;
    }
    m_data = doc.object();
    return true;
}

bool Preferences::save() const
{
    if (m_path.isEmpty())
        return false;
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly))
        return false;
    f.write(QJsonDocument(m_data).toJson(QJsonDocument::Indented));
    return f.commit();
}

QJsonValue Preferences::value(const QString& key) const
{
    return m_data.contains(key) ? m_data.value(key) : defaults().value(key);
}

void Preferences::setValue(const QString& key, const QJsonValue& value)
{
    m_data.insert(key, value);
}

QString Preferences::language() const { return oneOf(value("language"), kLanguages); }
QString Preferences::theme() const { return oneOf(value("theme"), kThemes); }
QString Preferences::newViews() const { return oneOf(value("new_views"), kViews); }
QString Preferences::openIfc() const { return oneOf(value("open_ifc"), kOpenIfc); }
QString Preferences::newProjectSchema() const { return oneOf(value("new_project_schema"), kNewSchema); }
QString Preferences::autoVersion() const { return oneOf(value("auto_version"), kAutoVersion); }
QString Preferences::authorName() const { return value("author_name").toString().trimmed(); }
QString Preferences::authorEmail() const { return value("author_email").toString().trimmed(); }

QString Preferences::templatesFolder() const
{
    const QString s = value("templates_folder").toString();
    return s.isEmpty() ? defaults().value("templates_folder").toString() : s;
}

QString Preferences::defaultProjectFolder() const
{
    const QString s = value("default_project_folder").toString().trimmed();
    return s.isEmpty() ? defaults().value("default_project_folder").toString() : s;
}

QString Preferences::backupFolder() const { return value("backup_folder").toString().trimmed(); }
QString Preferences::cacheFolder() const { return value("cache_folder").toString().trimmed(); }
QString Preferences::pluginFolder() const { return value("plugin_folder").toString().trimmed(); }

int Preferences::autoVersionEvery() const
{
    const QJsonValue v = value("auto_version_every");
    return v.isDouble() && v.toInt() >= 1 ? v.toInt() : 10;
}

double Preferences::largeIfcMb() const
{
    const QJsonValue v = value("large_ifc_mb");
    return v.isDouble() && v.toDouble() >= 0.0 ? v.toDouble() : 5.0;
}

bool Preferences::askImportStatus() const
{
    return value("ask_import_status").toBool(true);
}

int Preferences::drawingTimeout() const
{
    const QJsonValue v = value("drawing_timeout");
    return v.isDouble() && v.toInt() >= 0 ? v.toInt() : 300;
}

QString Preferences::drawingHlr() const
{
    return oneOf(value("drawing_hlr"), {QStringLiteral("exact"), QStringLiteral("poly")});
}

QString Preferences::scrollNavigation() const
{
    const QString v = value("scroll_navigation").toString();
    return v == QLatin1String("zoom") || v == QLatin1String("pan") || v == QLatin1String("precision")
        ? v : QStringLiteral("auto");
}

QString Preferences::trackerMode() const
{
    const QString v = value("tracker").toString();
    return v == QLatin1String("typing") || v == QLatin1String("off") ? v : QStringLiteral("always");
}

QString Preferences::angleMode() const
{
    const QString v = value("angle_mode").toString();
    return v == QLatin1String("relative") || v == QLatin1String("bearing") ? v : QStringLiteral("absolute");
}

QString Preferences::typedLengthUnit() const
{
    return value("typed_length_unit").toString() == QLatin1String("project") ? QStringLiteral("project")
                                                                             : QStringLiteral("metres");
}

bool Preferences::tabAnnotations() const { return value("tab_annotations").toBool(true); }

QStringList Preferences::pinnedPanels() const
{
    QStringList out;
    for (const auto& v : value("pinned_panels").toArray())
        if (v.isString())
            out << v.toString();
    return out;
}

QStringList Preferences::defaultToolbar()
{
    return {"actionSelectTool", "actionWallTool", "actionSlabTool", "actionColumnTool", "actionBeamTool",
        "actionDoorTool", "actionWindowTool", "actionStairTool", "actionRoofTool", "actionRoomTool",
        "actionLineTool", "actionDimensionTool", "actionTextTool", "actionSectionTool", "actionMoveTool",
        "actionRotateTool", "actionSplitTool", "actionTrimTool", "actionMirror", "actionMeasureTool"};
}

QStringList Preferences::toolbarTools() const
{
    QStringList out;
    for (const auto& v : value("toolbar_tools").toArray())
        if (v.isString())
            out << v.toString();
    return out;
}

bool Preferences::panelsShrinkFirst() const { return value("panels_shrink_first").toBool(false); }

double Preferences::fieldOfView() const
{
    const QJsonValue v = value("field_of_view");
    return v.isDouble() && v.toDouble() >= 5.0 && v.toDouble() <= 120.0 ? v.toDouble() : 45.0;
}

bool Preferences::northArrowPlans() const { return value("north_arrow").toBool(true); }
bool Preferences::meshVertexSnaps() const { return value("mesh_vertex_snaps").toBool(false); }
bool Preferences::keepRectanglesRectangular() const { return value("keep_rectangles_rectangular").toBool(false); }

// D92: the defaults a new underlay gets.
double Preferences::underlayOpacity() const
{
    const QJsonValue v = value("underlay_opacity");
    return v.isDouble() && v.toDouble() >= 0.05 && v.toDouble() <= 1.0 ? v.toDouble() : 0.5;
}

bool Preferences::underlayGreyscale() const { return value("underlay_greyscale").toBool(false); }
QString Preferences::underlayTint() const { return value("underlay_tint").toString().trimmed(); }
bool Preferences::underlayLayerPerFile() const { return value("underlay_layer_per_file").toBool(false); }

bool Preferences::titleBarLevels() const { return value("title_bar_levels").toBool(true); }
bool Preferences::titleBarCut() const { return value("title_bar_cut").toBool(true); }
bool Preferences::titleBarVersions() const { return value("title_bar_versions").toBool(true); }

QString Preferences::selectSimilarScope() const
{
    const QString v = value("select_similar_scope").toString();
    return v == QLatin1String("type") || v == QLatin1String("class") ? v : QStringLiteral("class_predefined");
}

QString Preferences::boxSelection() const
{
    const QString v = value("box_selection").toString();
    return v == QLatin1String("partial") || v == QLatin1String("entire") ? v : QStringLiteral("direction");
}

bool Preferences::splitJoin() const { return value("split_join").toBool(true); }

QString Preferences::gitServerUrl() const { return value("git_server_url").toString().trimmed(); }
QString Preferences::gitRemoteName() const
{
    const QString s = value("git_remote_name").toString().trimmed();
    return s.isEmpty() ? QStringLiteral("origin") : s;
}
QString Preferences::gitUsername() const
{
    const QString s = value("git_username").toString().trimmed();
    return s.isEmpty() ? QStringLiteral("token") : s;
}
bool Preferences::gitFetchOnOpen() const { return value("git_fetch_on_open").toBool(false); }
int Preferences::gitFetchMinutes() const
{
    const QJsonValue v = value("git_fetch_minutes");
    return v.isDouble() && v.toInt() > 0 ? v.toInt() : 0;
}
bool Preferences::gitPushAfterSave() const { return value("git_push_after_save").toBool(false); }
QString Preferences::gitPullDiverged() const { return oneOf(value("git_pull_diverged"), kPullModes); }
bool Preferences::gitPushTags() const { return value("git_push_tags").toBool(true); }
QString Preferences::httpProxy() const { return value("http_proxy").toString().trimmed(); }
QString Preferences::updateChannel() const { return oneOf(value("update_channel"), kUpdateChannels); }
bool Preferences::consoleOnStartup() const { return value("console_on_startup").toBool(false); }

QString Preferences::mergeProps() const
{
    // D92: merging collinear walls keeps the first's properties (default) or refuses when they differ.
    return value("merge_props").toString() == QLatin1String("refuse") ? QStringLiteral("refuse") : QStringLiteral("keep");
}

bool Preferences::trueLineWeights() const
{
    return value("true_line_weights").toBool(false);
}

int Preferences::recoveryMinutes() const
{
    const QJsonValue v = value("recovery_minutes");
    return v.isDouble() && v.toInt() >= 0 ? v.toInt() : 5;
}

QStringList Preferences::recent() const
{
    QStringList out;
    for (const auto& v : value("recent").toArray())
        if (!v.toString().isEmpty())
            out << v.toString();
    return out;
}

void Preferences::addRecent(const QString& path)
{
    QStringList r = recent();
    r.removeAll(path);
    r.prepend(path);
    while (r.size() > 10)
        r.removeLast();
    setValue("recent", QJsonArray::fromStringList(r));
}

QByteArray Preferences::windowGeometry() const
{
    return QByteArray::fromBase64(value("window_geometry").toString().toLatin1());
}

void Preferences::setWindowGeometry(const QByteArray& geometry)
{
    setValue("window_geometry", QString::fromLatin1(geometry.toBase64()));
}

QByteArray Preferences::layout() const
{
    return QByteArray::fromBase64(value("layout").toString().toLatin1());
}

void Preferences::setLayout(const QByteArray& state)
{
    setValue("layout", QString::fromLatin1(state.toBase64()));
}

QJsonObject Preferences::workspaces() const
{
    return value("workspaces").toObject();
}

void Preferences::saveWorkspace(const QString& name, const QByteArray& state)
{
    QJsonObject all = workspaces();
    all.insert(name, QString::fromLatin1(state.toBase64()));
    setValue("workspaces", all);
}

void Preferences::deleteWorkspace(const QString& name)
{
    QJsonObject all = workspaces();
    all.remove(name);
    setValue("workspaces", all);
}

bool Preferences::toolbarVisible(const QString& name, bool fallback) const
{
    const QJsonObject all = value("toolbars").toObject();
    return all.contains(name) ? all.value(name).toBool(fallback) : fallback;
}

void Preferences::setToolbarVisible(const QString& name, bool visible)
{
    QJsonObject all = value("toolbars").toObject();
    all.insert(name, visible);
    setValue("toolbars", all);
}

} // namespace kimbim
