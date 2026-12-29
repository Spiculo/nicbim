// SPDX-License-Identifier: GPL-3.0-or-later
// Checks (D81): schema validation, IDS, clash detection and model checks. MainWindow members kept in
// their own file; the checks themselves run in Python (kimbim.checks), on a worker thread.
#include "MainWindow.h"

#include "ChecksPanel.h"
#include "DockLayout.h"
#include "ModelTreePanel.h"
#include "PythonEngine.h"
#include "StatusStrip.h"
#include "Viewport.h"

#include <QAction>
#include <QApplication>
#include <QDialog>
#include <QDialogButtonBox>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QFileDialog>
#include <QFileInfo>
#include <QJsonDocument>
#include <QLabel>
#include <QMenu>
#include <QPointer>
#include <QProgressDialog>
#include <QStyle>
#include <QTimer>
#include <QTreeWidget>
#include <QVBoxLayout>

#include <DockManager.h>
#include <DockWidget.h>

#include <algorithm>
#include <limits>

namespace kimbim {

namespace {

QString compact(const QJsonObject& o)
{
    return QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact));
}

QStringList strings(const QJsonValue& v)
{
    QStringList out;
    for (const auto& x : v.toArray())
        out << x.toString();
    return out;
}

QString checkTitle(const QString& check)
{
    if (check == QLatin1String("schema"))
        return MainWindow::tr("Schema validation");
    if (check == QLatin1String("ids"))
        return MainWindow::tr("IDS");
    if (check == QLatin1String("clash"))
        return MainWindow::tr("Clash detection");
    if (check == QLatin1String("rules"))
        return MainWindow::tr("Rules");
    return MainWindow::tr("Model checks");
}

} // namespace

ChecksPanel* MainWindow::checksPanel()
{
    if (m_checks) {
        m_dock->raisePanel(QStringLiteral("checks"));
        return m_checks;
    }
    m_checks = new ChecksPanel(this);
    m_dock->addPanel(QStringLiteral("checks"), tr("Checks"), m_checks); // View > Panels: Check model... (D90)
    connect(m_checks, &ChecksPanel::refreshRequested, this, &MainWindow::refreshChecks);
    connect(m_checks, &ChecksPanel::runRequested, this,
        [this](const QStringList& checks, const QJsonObject& options) { runChecks(checks, options); });
    connect(m_checks, &ChecksPanel::issueActivated, this, &MainWindow::showIssue);
    connect(m_checks, &ChecksPanel::addIdsRequested, this, [this] {
        if (m_quiet)
            return;
        const QStringList paths = QFileDialog::getOpenFileNames(this, tr("Add IDS files"), QString(),
            tr("Information Delivery Specification (*.ids *.xml)"));
        for (const QString& p : paths)
            addIdsFile(p);
    });
    connect(m_checks, &ChecksPanel::linkIdsRequested, this, [this] { // D92: link an IDS kept in a folder
        if (m_quiet)
            return;
        const QString path = QFileDialog::getOpenFileName(this, tr("Link IDS files"), QString(),
            tr("Information Delivery Specification (*.ids *.xml)"));
        if (!path.isEmpty())
            linkIdsFile(path);
    });
    connect(m_checks, &ChecksPanel::removeIdsRequested, this, &MainWindow::removeIdsFile);
    connect(m_checks, &ChecksPanel::sendToIssuesRequested, this, [this](const QJsonArray& findings) {
        const QJsonObject r = bridge("issues_from_findings",
            {QString::fromUtf8(QJsonDocument(findings).toJson(QJsonDocument::Compact)), QStringLiteral("Clash")});
        if (!r.value("ok").toBool()) {
            showError(tr("Send to issues"), r.value("error").toString());
            return;
        }
        reloadProjectSettings(); // the issues live in the project settings
        m_status->showMessage(tr("%n issue(s) made; see Model > Analysis and checking > Issues", nullptr,
            r.value("created").toInt()));
    });
    connect(m_checks, &ChecksPanel::exportReportRequested, this, [this] {
        if (m_quiet)
            return;
        const QString path = QFileDialog::getSaveFileName(this, tr("IDS report"), QStringLiteral("ids-report.html"),
            tr("HTML report (*.html);;JSON report (*.json)"));
        if (!path.isEmpty())
            exportIdsReport(path);
    });
    connect(m_checks, &ChecksPanel::saveClashSetRequested, this, &MainWindow::saveClashSet);
    connect(m_checks, &ChecksPanel::deleteClashSetRequested, this, &MainWindow::deleteClashSet);
    connect(m_checks, &ChecksPanel::precommitChanged, this,
        [this](const QJsonArray& entries) { setProjectSettings({{"precommit_checks", entries}}); }); // M6
    // D413: the rules
    m_checks->setRuleChoices(bridge("rule_choices").value("subjects").toArray());
    connect(m_checks, &ChecksPanel::saveRuleRequested, this, [this](const QString& name, const QJsonObject& rule, const QString& replaces) {
        editRules("save_rule", {name, compact(rule), replaces});
    });
    connect(m_checks, &ChecksPanel::rulesChangeRequested, this, [this](const QStringList& names, const QString& action) {
        editRules("change_rules", {QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(names)).toJson(QJsonDocument::Compact)), action});
    });
    connect(m_checks, &ChecksPanel::importRulesRequested, this, [this] {
        const QString path = QFileDialog::getOpenFileName(this, tr("Import rules"), QString(), tr("NicBim rules (*.json)"));
        if (!path.isEmpty())
            editRules("import_rules", {path});
    });
    connect(m_checks, &ChecksPanel::exportRulesRequested, this, [this] {
        const QString path = QFileDialog::getSaveFileName(this, tr("Export rules"), QStringLiteral("rules.json"),
            tr("NicBim rules (*.json)"));
        if (path.isEmpty())
            return;
        const QJsonObject r = bridge("export_rules", {path});
        if (r.value("ok").toBool())
            m_status->showMessage(tr("Exported %1").arg(QFileInfo(path).fileName()));
        else
            showError(tr("Rules"), r.value("error").toString());
    });
    connect(m_checks, &ChecksPanel::liveToggled, this, [this](bool on) {
        setProjectSettings({{"live_checks", on}});
        checkLive();
    });
    refreshChecks();
    m_dock->raisePanel(QStringLiteral("checks"));
    return m_checks;
}

void MainWindow::refreshChecks()
{
    if (!m_checks)
        return;
    m_checks->setIdsFiles(m_settings.value("ids_files").toObject().keys());
    m_checks->setClashSets(m_settings.value("clash_sets").toObject());
    m_checks->setPrecommit(m_settings.value("precommit_checks").toArray());
    m_checks->setRules(bridge("rule_list").value("rules").toObject());
    m_checks->setLive(m_settings.value("live_checks").toBool(true));
    const QJsonObject choices = bridge("query_choices");
    m_checks->setChoices(strings(choices.value("classes")), m_settings.value("selection_criteria").toObject().keys(),
        m_settings.value("selection_sets").toObject().keys());
}

bool MainWindow::runChecks(const QStringList& checks, const QJsonObject& options)
{
    ChecksPanel* panel = checksPanel();
    if (!PythonEngine::instance().isRunning() || m_loading) {
        panel->setSummary(tr("Open a model first"));
        return false;
    }
    // One worker thread per check, behind a window-modal progress dialog: the window keeps painting,
    // nothing edits the model meanwhile, and Cancel stops the running check (kimbim.checks).
    m_recoveryTimer.stop();
    panel->clearResults();
    m_liveShown = false;
    QProgressDialog progress(tr("Checking..."), tr("Cancel"), 0, int(checks.size()), this);
    progress.setWindowTitle(tr("Checks"));
    progress.setWindowModality(Qt::WindowModal);
    progress.setMinimumDuration(m_quiet ? std::numeric_limits<int>::max() : 0);
    bool cancelled = false;
    connect(&progress, &QProgressDialog::canceled, this, [&cancelled] {
        cancelled = true;
        PythonEngine::instance().callJson("cancel_checks", {});
    });
    QApplication::setOverrideCursor(Qt::BusyCursor);
    QElapsedTimer clock;
    clock.start();
    int issues = 0, errors = 0, ran = 0;
    const QString opts = compact(options);
    for (int i = 0; i < checks.size() && !cancelled; ++i) {
        progress.setLabelText(tr("Checking: %1 (%2 of %3)...").arg(checkTitle(checks[i])).arg(i + 1).arg(checks.size()));
        progress.setValue(i);
        QJsonObject r;
        QString error;
        const QByteArray check = checks[i].toUtf8();
        QThread* worker = QThread::create([&r, &error, check, opts] {
            r = PythonEngine::instance().callJson("run_check", {QString::fromUtf8(check), opts}, &error).object();
        });
        QEventLoop loop;
        connect(worker, &QThread::finished, &loop, &QEventLoop::quit);
        worker->start();
        // Shown at once (window-modal) unless quiet: then no user input reaches the window either.
        loop.exec(m_quiet ? QEventLoop::ExcludeUserInputEvents : QEventLoop::AllEvents);
        worker->wait();
        delete worker;
        if (r.isEmpty())
            r = QJsonObject{{"ok", false}, {"error", error.isEmpty() ? tr("no answer") : error}};
        r.insert("check", checks[i]);
        if (!r.contains("title"))
            r.insert("title", checkTitle(checks[i]));
        panel->addResult(r);
        if (r.value("ok").toBool()) {
            ++ran;
            issues += r.value("total").toInt();
            errors += r.value("counts").toObject().value("error").toInt();
            m_timings[QStringLiteral("check_") + checks[i]] += r.value("seconds").toDouble() * 1000.0;
        }
    }
    progress.setValue(int(checks.size()));
    QApplication::restoreOverrideCursor();
    restartRecoveryTimer();
    const double seconds = clock.elapsed() / 1000.0;
    QString summary = cancelled ? tr("Stopped after %1 s").arg(seconds, 0, 'f', 1)
                                : tr("%n issue(s)", nullptr, issues) + QStringLiteral(" · ")
            + tr("%n error(s)", nullptr, errors) + QStringLiteral(" · ") + tr("%1 s").arg(seconds, 0, 'f', 1);
    panel->setSummary(summary);
    m_status->showMessage(tr("Checks: %1").arg(summary));
    return !cancelled && ran == checks.size();
}

// ---------------------------------------------------------------- D413: rules and the check while drawing

bool MainWindow::editRules(const char* fn, const QStringList& args)
{
    const QJsonObject r = bridge(fn, args);
    if (!r.value("ok").toBool()) {
        showError(tr("Rules"), r.value("error").toString());
        refreshChecks();
        return false;
    }
    loadProjectSettings();
    afterEdit(r);
    refreshChecks();
    return true;
}

void MainWindow::noteLiveEdit(const QJsonObject& geometry)
{
    if (!m_liveTimer) {
        m_liveTimer = new QTimer(this);
        m_liveTimer->setSingleShot(true);
        connect(m_liveTimer, &QTimer::timeout, this, &MainWindow::checkLive);
        connect(this, &MainWindow::loadFinished, m_liveTimer, [this] { // another model
            m_liveTimer->stop();
            m_liveChanged.clear();
            m_liveRemoved.clear();
            m_liveIssues = QJsonArray();
            updateLiveIssues(QString());
        });
    }
    for (const QString& g : strings(geometry.value("changed"))) {
        m_liveChanged.insert(g);
        m_liveRemoved.remove(g);
    }
    for (const QString& g : strings(geometry.value("removed"))) {
        m_liveRemoved.insert(g);
        m_liveChanged.remove(g);
    }
    if (m_selection.size() <= 200) // a property or a name changed: no geometry did
        for (const QString& g : std::as_const(m_selection))
            m_liveChanged.insert(g);
    if (m_checks && m_checks->isVisible())
        m_checks->setRules(bridge("rule_list").value("rules").toObject()); // undo changes them too
    // After a pause, and a longer one where the check takes longer.
    m_liveTimer->start(int(std::clamp(m_liveSeconds * 4000.0, 400.0, 6000.0)));
}

void MainWindow::checkLive()
{
    if (m_loading || !PythonEngine::instance().isRunning())
        return;
    if (m_liveTimer && (QApplication::mouseButtons() != Qt::NoButton || m_snapPending)) { // in the middle of a drag
        m_liveTimer->start(400);
        return;
    }
    if (m_liveTimer)
        m_liveTimer->stop();
    QElapsedTimer clock;
    clock.start();
    double gap = 0.01;
    const QJsonObject sets = m_settings.value("clash_sets").toObject();
    for (const auto& s : sets)
        if (s.toObject().value("mode").toString() == QLatin1String("clearance"))
            gap = std::max(gap, s.toObject().value("clearance").toDouble(m_settings.value("check_clearance").toDouble(0.05)));
    const QStringList changed(m_liveChanged.begin(), m_liveChanged.end()), removed(m_liveRemoved.begin(), m_liveRemoved.end());
    m_liveChanged.clear();
    m_liveRemoved.clear();
    const QStringList near = sets.isEmpty() || changed.size() > 500 ? QStringList() : m_viewport->elementsNear(changed, gap);
    auto list = [](const QStringList& l) {
        return QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(l)).toJson(QJsonDocument::Compact));
    };
    const QJsonObject r = bridge("live_check", {list(changed), list(removed), list(near)});
    if (r.value("more").toBool() && m_liveTimer) { // the first shapes of a large model: a slice at a time
        m_liveTimer->start(60);
        return;
    }
    m_liveSeconds = double(clock.elapsed()) / 1000.0;
    m_timings[QStringLiteral("check_live")] += m_liveSeconds * 1000.0;
    m_liveIssues = r.value("issues").toArray();
    const QJsonArray fresh = r.value("new").toArray();
    updateLiveIssues(fresh.isEmpty() ? QString() : fresh.last().toObject().value("message").toString());
}

void MainWindow::updateLiveIssues(const QString& newest)
{
    QStringList lines;
    for (int i = 0; i < std::min<int>(10, int(m_liveIssues.size())); ++i)
        lines << m_liveIssues[i].toObject().value("message").toString();
    m_status->setLiveIssues(int(m_liveIssues.size()), newest, lines.join(QLatin1Char('\n')));
    if (m_liveShown && m_checks)
        showLiveIssues();
}

void MainWindow::showLiveIssues()
{
    ChecksPanel* panel = m_liveShown && m_checks ? m_checks : checksPanel(); // already there: don't take the focus
    m_liveShown = true;
    int errors = 0;
    for (const auto& i : std::as_const(m_liveIssues))
        errors += i.toObject().value("severity").toString() == QLatin1String("error");
    const int total = int(m_liveIssues.size());
    panel->clearResults();
    panel->addResult({{"ok", true}, {"title", tr("Your changes")}, {"issues", m_liveIssues}, {"total", total},
        {"counts", QJsonObject{{"error", errors}, {"warning", total - errors}}}, {"seconds", m_liveSeconds}});
    panel->setSummary(tr("%n issue(s)", nullptr, total));
}

void MainWindow::showVersionChecks(const QString& rev)
{
    const QJsonObject r = bridge("version_checks", {rev});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not read the version's checks: %1").arg(r.value("error").toString()));
        return;
    }
    QDialog dialog(this);
    dialog.setObjectName(QStringLiteral("versionChecksDialog"));
    dialog.setWindowTitle(tr("Checks recorded with the version"));
    auto* layout = new QVBoxLayout(&dialog);
    const QJsonArray checks = r.value("checks").toArray();
    if (checks.isEmpty()) {
        layout->addWidget(new QLabel(tr("No checks were recorded with this version."), &dialog));
    } else {
        auto* tree = new QTreeWidget(&dialog);
        tree->setObjectName(QStringLiteral("versionCheckResults"));
        tree->setColumnCount(2);
        tree->setHeaderLabels({tr("Check"), tr("Result")});
        for (const auto& value : checks) {
            const QJsonObject check = value.toObject();
            const QString mode = check.value("mode").toString();
            const bool failed = check.value("failed").toBool();
            const QString result = !check.value("ok").toBool()
                ? tr("Could not run: %1").arg(check.value("error").toString())
                : tr("%1 — %n issue(s)", nullptr, check.value("total").toInt())
                      .arg(mode == QLatin1String("block") ? tr("Blocking") : tr("Warning"));
            auto* item = new QTreeWidgetItem(tree, {check.value("title").toString(), result});
            if (!failed)
                item->setIcon(0, dialog.style()->standardIcon(QStyle::SP_DialogApplyButton));
            else
                item->setIcon(0, dialog.style()->standardIcon(QStyle::SP_MessageBoxWarning));
            for (const auto& issueValue : check.value("issues").toArray()) {
                const QJsonObject issue = issueValue.toObject();
                QStringList elements;
                const QJsonArray labels = issue.value("labels").toArray();
                const QJsonArray guids = issue.value("guids").toArray();
                for (int i = 0; i < guids.size(); ++i)
                    elements << QStringLiteral("%1 [%2]").arg(i < labels.size() ? labels[i].toString() : QString(),
                        guids[i].toString());
                new QTreeWidgetItem(item, {issue.value("message").toString(), elements.join(QStringLiteral(", "))});
            }
            item->setExpanded(failed);
        }
        layout->addWidget(tree, 1);
    }
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    layout->addWidget(buttons);
    dialog.resize(560, 360);
    dialog.exec();
}

void MainWindow::showIssue(const QStringList& guids)
{
    // What can be selected is (hidden or locked elements are not); the view shows them all.
    applySelection(guids, QStringLiteral("replace"));
    if (!guids.isEmpty())
        m_viewport->fitTo(guids);
}

bool MainWindow::addIdsFile(const QString& path)
{
    const QJsonObject r = bridge("read_ids_file", {path});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not add the IDS file: %1").arg(r.value("error").toString()));
        if (m_checks)
            m_checks->setSummary(r.value("error").toString());
        return false;
    }
    QJsonObject table = m_settings.value("ids_files").toObject();
    table.insert(r.value("name").toString(), r.value("xml").toString());
    const bool ok = setProjectSettings({{"ids_files", table}});
    if (ok)
        m_status->showMessage(tr("IDS file %1 added to the project (%n specification(s))", nullptr,
            r.value("specifications").toInt()).arg(r.value("name").toString()));
    refreshChecks();
    return ok;
}

bool MainWindow::linkIdsFile(const QString& path)
{
    // D92: keep the IDS as a path into a (shared) folder; the check reads it when it runs, so editing
    // it there updates the check without re-adding it. Read once now to validate it and get its name.
    const QJsonObject r = bridge("read_ids_file", {path});
    if (!r.value("ok").toBool()) {
        m_status->showMessage(tr("Could not link the IDS file: %1").arg(r.value("error").toString()));
        return false;
    }
    QJsonObject table = m_settings.value("ids_files").toObject();
    table.insert(r.value("name").toString(), QJsonObject{{"path", path}});
    const bool ok = setProjectSettings({{"ids_files", table}});
    if (ok)
        m_status->showMessage(tr("IDS file %1 linked from %2 (%n specification(s))", nullptr,
            r.value("specifications").toInt()).arg(r.value("name").toString(), path));
    refreshChecks();
    return ok;
}

bool MainWindow::removeIdsFile(const QString& name)
{
    QJsonObject table = m_settings.value("ids_files").toObject();
    if (!table.contains(name))
        return false;
    table.remove(name);
    const bool ok = setProjectSettings({{"ids_files", table}});
    refreshChecks();
    return ok;
}

bool MainWindow::exportIdsReport(const QString& path)
{
    const QJsonObject r = bridge("export_ids_report", {path});
    const QString message = r.value("ok").toBool() ? tr("IDS report saved: %1").arg(QFileInfo(path).fileName())
                                                   : tr("Could not save the IDS report: %1").arg(r.value("error").toString());
    m_status->showMessage(message);
    if (m_checks)
        m_checks->setSummary(message);
    return r.value("ok").toBool();
}

bool MainWindow::saveClashSet(const QString& name, const QJsonObject& set, const QString& replaces)
{
    QJsonObject table = m_settings.value("clash_sets").toObject();
    if (!replaces.isEmpty() && replaces != name)
        table.remove(replaces);
    table.insert(name, set);
    const bool ok = setProjectSettings({{"clash_sets", table}});
    if (ok)
        m_status->showMessage(tr("Clash set %1 saved in the project").arg(name));
    refreshChecks();
    return ok;
}

bool MainWindow::deleteClashSet(const QString& name)
{
    QJsonObject table = m_settings.value("clash_sets").toObject();
    if (!table.contains(name))
        return false;
    table.remove(name);
    const bool ok = setProjectSettings({{"clash_sets", table}});
    refreshChecks();
    return ok;
}

} // namespace kimbim
