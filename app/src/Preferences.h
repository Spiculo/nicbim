// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QByteArray>
#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QString>
#include <QStringList>

namespace kimbim {
// User preferences, per computer (D72): a readable preferences.json in the user's settings folder.
class Preferences {
public:
    explicit Preferences(const QString& path = QString()); // empty: in memory only (tests, self-test)
    static QString defaultPath();       // AppConfigLocation/preferences.json
    static QJsonObject defaults();
    bool load();                        // false if the file was garbled (kept aside as <file>.bad)
    bool save() const;                  // false if it could not be written (or in memory only)
    QString path() const { return m_path; }
    QJsonValue value(const QString& key) const;  // falls back to defaults()
    void setValue(const QString& key, const QJsonValue& value);
    // D390: the preferences an agent may change when the user confirms: {key, value, default, choices?,
    // min?, max?, private?}. Private ones (the user's name, e-mail, proxy) are listed without their value.
    QJsonArray listed() const;
    static QString refusal(const QString& key, const QJsonValue& value); // why `value` can't be set; empty: it can
    static bool isSensitive(const QString& key); // decides which code runs or where data is sent
    QString language() const;           // "auto", "en" or "es"
    QString theme() const;              // "system", "light" or "dark"
    QString templatesFolder() const;
    QString defaultProjectFolder() const;
    QString backupFolder() const;       // empty: the app data folder
    QString cacheFolder() const;
    QString pluginFolder() const;
    QString authorName() const;
    QString authorEmail() const;
    QString newViews() const;           // "tab" or "window"
    QString openIfc() const;            // "make_nic" or "edit_ifc"
    QString newProjectSchema() const;   // D241: "IFC4" (default) or "IFC4X3", the built-in template's schema
    QString autoVersion() const;        // "off", "saves" or "minutes"
    int autoVersionEvery() const;
    int recoveryMinutes() const;
    bool trueLineWeights() const;
    QString scrollNavigation() const;   // D89/D92: "auto", "zoom" (mouse), "pan" (Mac trackpad) or "precision" (fine pan)
    QString trackerMode() const;        // D92: "always", "typing" or "off"
    QString angleMode() const;          // D92: "absolute", "relative" or "bearing"
    QString typedLengthUnit() const;    // D92: typed lengths in metres ("metres") or the project unit
    bool tabAnnotations() const;        // D92: Tab cycling reaches annotations (on)
    QStringList pinnedPanels() const;   // D92: panels pinned as permanent tabs
    static QStringList defaultToolbar(); // D407: the left toolbar's tools (action names), in order
    QStringList toolbarTools() const;    // the user's; the default ones until they change them
    bool panelsShrinkFirst() const;     // D92: on a small screen the panels shrink before the views (off)
    double fieldOfView() const;         // D92: the perspective camera's vertical field of view, degrees (default 45)
    bool northArrowPlans() const;       // D92: show the plan north indicator (on once true north is set)
    bool meshVertexSnaps() const;       // D92: snap to element mesh vertices while drawing (off)
    bool keepRectanglesRectangular() const; // D92: dragging a rectangle grip keeps it rectangular (off)
    // D92: the defaults a new underlay gets.
    double underlayOpacity() const;
    bool underlayGreyscale() const;
    QString underlayTint() const;       // "#rrggbb" or "" (none)
    bool underlayLayerPerFile() const;  // put each new underlay on its own layer, named after the file
    // D92: which controls the title bar holds (all on by default).
    bool titleBarLevels() const;
    bool titleBarCut() const;
    bool titleBarVersions() const;
    // D92: selection
    QString selectSimilarScope() const; // "class_predefined", "type" or "class"
    QString boxSelection() const;       // "direction", "partial" or "entire"
    bool splitJoin() const;             // D92: split/trim pieces are joined (Ctrl inverts)
    QString mergeProps() const;         // D92: merging keeps the first's properties ("keep") or refuses ("refuse")
    double largeIfcMb() const;
    // R4 follow-up: NicGit and other Git remotes.
    QString gitServerUrl() const;       // default server shown when a remote is added
    QString gitRemoteName() const;      // "origin"
    QString gitUsername() const;        // "token"; NicGit accepts any name with a PAT as the password
    bool gitFetchOnOpen() const;
    int gitFetchMinutes() const;        // 0: off
    bool gitPushAfterSave() const;
    QString gitPullDiverged() const;    // "refuse", "merge", "force_remote" or "force_local"
    bool gitPushTags() const;
    QString httpProxy() const;
    QString updateChannel() const;      // "off", "stable" or "beta"
    bool consoleOnStartup() const;
    bool askImportStatus() const;       // D74: opening an IFC offers to mark elements without a renovation status          // an IFC this large asks before making a .nic; 0: never asks
    // Drawing generation: how long to wait before giving up (seconds; 0 = no limit) and the
    // hidden-line mode ("exact" is faster on BREP-heavy models, "poly" on curved ones).
    int drawingTimeout() const;
    QString drawingHlr() const;
    QStringList recent() const;
    void addRecent(const QString& path); // most recent first, no duplicates, at most 10
    QByteArray layout() const;
    void setLayout(const QByteArray& state);
    QJsonObject workspaces() const;                 // named saved dock layouts (D131)
    void saveWorkspace(const QString& name, const QByteArray& state);
    void deleteWorkspace(const QString& name);
    bool toolbarVisible(const QString& name, bool fallback = true) const; // D135
    void setToolbarVisible(const QString& name, bool visible);
    QByteArray windowGeometry() const; // D75: the main window's size, position and maximized state
    void setWindowGeometry(const QByteArray& geometry);
private:
    QString m_path;
    QJsonObject m_data; // only what was set or loaded; unknown keys survive a save
};
}
