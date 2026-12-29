// SPDX-License-Identifier: GPL-3.0-or-later
// Model > Construction sequence... (4D, D411): MainWindow members kept in their own file. The panel under the views has the
// tasks and their bars; sequencing.py keeps them in the model. Playing the schedule hides what is not built yet, as a hidden
// layer does, and colours what is being worked on. Nothing of that is saved.
#include "MainWindow.h"

#include "ConstructionPanel.h"
#include "DockLayout.h"
#include "ModelTreePanel.h"
#include "StatusStrip.h"
#include "Viewport.h"

#include <QAction>
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QDateEdit>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QDoubleSpinBox>
#include <QFile>
#include <QFileDialog>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLabel>
#include <QListWidget>
#include <QLocale>
#include <QMenu>
#include <QMessageBox>
#include <QPainter>
#include <QProgressDialog>
#include <QPushButton>
#include <QSpinBox>
#include <QTemporaryDir>
#include <QTimer>
#include <QVBoxLayout>

#include <DockWidget.h>

namespace kimbim {

namespace {

QString compact(const QJsonObject& o)
{
    return QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact));
}

QString compact(const QJsonArray& a)
{
    return QString::fromUtf8(QJsonDocument(a).toJson(QJsonDocument::Compact));
}

QString compact(const QStringList& list)
{
    return compact(QJsonArray::fromStringList(list));
}

QString iso(const QDate& d)
{
    return d.toString(Qt::ISODate);
}

// The day and what is at work, in a corner of a video's picture.
void drawDay(QImage& image, const QDate& date, const QStringList& work)
{
    QPainter p(&image);
    p.setRenderHint(QPainter::Antialiasing);
    QFont font = QApplication::font();
    font.setPixelSize(std::max(11, image.height() / 30));
    QFont bold = font;
    bold.setBold(true);
    QStringList lines{QLocale().toString(date, QLocale::LongFormat)};
    lines += work.mid(0, 4);
    if (work.size() > 4)
        lines << QStringLiteral("+%1").arg(work.size() - 4);
    const QFontMetrics fm(bold);
    int width = 0;
    for (const QString& l : lines)
        width = std::max(width, fm.horizontalAdvance(l));
    const int pad = fm.height() / 2;
    const QRect box(pad, image.height() - pad * 3 - int(lines.size()) * fm.height(), width + 2 * pad,
        int(lines.size()) * fm.height() + 2 * pad);
    p.setPen(Qt::NoPen);
    p.setBrush(QColor(0, 0, 0, 150));
    p.drawRoundedRect(box, 4, 4);
    p.setPen(Qt::white);
    for (int i = 0; i < lines.size(); ++i) {
        p.setFont(i ? font : bold);
        p.drawText(box.left() + pad, box.top() + pad + fm.ascent() + i * fm.height(), lines[i]);
    }
}

} // namespace

ConstructionPanel* MainWindow::constructionPanel()
{
    if (!m_construction) {
        m_construction = new ConstructionPanel(this);
        m_dock->addBottom(QStringLiteral("construction"), tr("Construction sequence"), m_construction);
        m_constructionTimer = new QTimer(this);
        m_constructionTimer->setInterval(40);
        connect(m_constructionTimer, &QTimer::timeout, this, &MainWindow::constructionTick);
        connect(this, &MainWindow::loadFinished, m_construction, [this] {
            stopConstruction();
            refreshConstruction();
        });
        ConstructionPanel* p = m_construction;
        connect(p, &ConstructionPanel::shown, this, &MainWindow::refreshConstruction);
        connect(p, &ConstructionPanel::hidden, this, &MainWindow::stopConstruction);
        connect(p, &ConstructionPanel::dateRequested, this, [this](const QDate& d) {
            playConstruction(false);
            showConstructionDate(d);
        });
        connect(p, &ConstructionPanel::playRequested, this, &MainWindow::playConstruction);
        connect(p, &ConstructionPanel::stopRequested, this, &MainWindow::stopConstruction);
        connect(p, &ConstructionPanel::videoRequested, this, &MainWindow::constructionVideoDialog);
        connect(p, &ConstructionPanel::addRequested, this, [this] {
            QJsonObject task{{"name", tr("New task")}};
            const QStringList chosen = m_construction->selectedTasks(); // beside the chosen one, and after it
            for (const auto& v : m_construction->tasks()) {
                const QJsonObject t = v.toObject();
                if (chosen.size() == 1 && t.value("id").toString() == chosen.first()) {
                    task["parent"] = t.value("parent");
                    if (!t.value("summary").toBool())
                        task["predecessors"] = t.value("code");
                }
            }
            const QJsonObject r = editConstruction("save_construction_task", {compact(task)});
            if (r.value("ok").toBool())
                m_construction->selectTask(r.value("id").toString());
        });
        connect(p, &ConstructionPanel::changeRequested, this, [this](const QString& id, QJsonObject fields) {
            fields["id"] = id;
            editConstruction("save_construction_task", {compact(fields)});
        });
        connect(p, &ConstructionPanel::deleteRequested, this,
            [this](const QStringList& ids) { editConstruction("delete_construction_tasks", {compact(ids)}); });
        connect(p, &ConstructionPanel::assignRequested, this, [this](const QString& id) {
            if (m_selection.isEmpty()) {
                m_status->showMessage(tr("Select the elements first"));
                return;
            }
            const QJsonObject r = editConstruction("assign_construction_task", {compact(m_selection), id});
            if (r.value("ok").toBool())
                m_status->showMessage(tr("%n element(s) assigned", nullptr, r.value("assigned").toInt()));
        });
        connect(p, &ConstructionPanel::unassignRequested, this, [this](const QString& id) {
            if (m_selection.isEmpty())
                m_status->showMessage(tr("Select the elements first"));
            else
                editConstruction("unassign_construction_task", {compact(m_selection), id});
        });
        connect(p, &ConstructionPanel::selectElementsRequested, this, [this](const QStringList& guids) {
            m_viewport->selectGuids(guids);
            setSelection(guids);
        });
        connect(p, &ConstructionPanel::selectUnscheduledRequested, this, [this] {
            QStringList guids;
            for (const auto& g : bridge("construction_unscheduled").value("guids").toArray())
                guids << g.toString();
            m_viewport->selectGuids(guids);
            setSelection(guids);
            m_status->showMessage(tr("%n element(s) without a task", nullptr, int(guids.size())));
        });
        connect(p, &ConstructionPanel::generateRequested, this, &MainWindow::generateConstructionDialog);
        connect(p, &ConstructionPanel::calendarRequested, this, &MainWindow::constructionCalendarDialog);
        connect(p, &ConstructionPanel::importRequested, this, [this] {
            const QString path = QFileDialog::getOpenFileName(this, tr("Import schedule"), QString(),
                tr("Schedules (*.xml *.xer);;Microsoft Project XML (*.xml);;Primavera P6 (*.xer)"));
            if (!path.isEmpty())
                importConstruction(path);
        });
    }
    m_dock->raisePanel(QStringLiteral("construction"));
    refreshConstruction();
    return m_construction;
}

QJsonObject MainWindow::editConstruction(const char* fn, const QStringList& args)
{
    const QJsonObject r = bridge(fn, args);
    if (r.value("ok").toBool()) {
        afterEdit(r); // fills the panel too
    } else {
        refreshConstruction(); // the table shows what was typed: back to what the model has
        showError(tr("Construction sequence"), r.value("error").toString());
    }
    return r;
}

void MainWindow::refreshConstruction()
{
    if (!m_construction || !m_construction->isVisible())
        return;
    const QJsonObject schedule = bridge("construction_schedule");
    m_construction->setSchedule(schedule.value("ok").toBool() ? schedule : QJsonObject());
    if (!m_constructionDate.isValid())
        return;
    if (m_construction->tasks().isEmpty()) {
        stopConstruction();
        return;
    }
    const QDate date = m_constructionDate;
    m_constructionSteps.clear(); // the plan changed: read its timeline again
    m_constructionDate = QDate();
    showConstructionDate(date);
}

bool MainWindow::loadConstructionTimeline()
{
    if (!m_constructionSteps.isEmpty())
        return true;
    const QJsonObject r = bridge("construction_timeline");
    if (!r.value("ok").toBool()) {
        m_status->showMessage(r.value("error").toString());
        return false;
    }
    m_constructionApplied = -1;
    m_constructionState.clear();
    for (const auto& v : r.value("steps").toArray()) {
        const QJsonObject step = v.toObject();
        QHash<QString, QString> states;
        const QJsonObject changes = step.value("states").toObject();
        for (auto it = changes.constBegin(); it != changes.constEnd(); ++it)
            states.insert(it.key(), it.value().toString());
        m_constructionSteps.append({QDate::fromString(step.value("date").toString(), Qt::ISODate), states});
    }
    m_constructionStart = QDate::fromString(r.value("start").toString(), Qt::ISODate);
    m_constructionFinish = QDate::fromString(r.value("finish").toString(), Qt::ISODate);
    return !m_constructionSteps.isEmpty();
}

void MainWindow::showConstructionDate(const QDate& wanted)
{
    if (!wanted.isValid() || !loadConstructionTimeline())
        return;
    const QDate date = std::clamp(wanted, m_constructionStart, m_constructionFinish.addDays(1));
    if (date == m_constructionDate)
        return;
    if (!m_constructionDate.isValid()) { // the colours of the works replace these
        endCompare();
        if (QAction* utilisation = findChild<QAction*>(QStringLiteral("actionShowUtilisation")); utilisation && utilisation->isChecked())
            utilisation->trigger();
    }
    m_constructionDate = date;
    int target = 0; // the first step is the day before the works begin
    while (target + 1 < m_constructionSteps.size() && m_constructionSteps[target + 1].first <= date)
        ++target;
    if (target < m_constructionApplied) { // back in time: from the beginning
        m_constructionApplied = -1;
        m_constructionState.clear();
    }
    const bool changed = target != m_constructionApplied;
    while (m_constructionApplied < target)
        m_constructionState.insert(m_constructionSteps[++m_constructionApplied].second);
    if (changed)
        applyConstruction();
    if (m_construction)
        m_construction->setDate(date);
}

void MainWindow::applyConstruction()
{
    if (!m_viewport)
        return;
    QSet<QString> hidden = m_layerHiddenNow;
    QHash<QString, QColor> colours;
    if (m_constructionDate.isValid())
        for (auto it = m_constructionState.cbegin(); it != m_constructionState.cend(); ++it) {
            if (it.value() == QLatin1String("future") || it.value() == QLatin1String("gone"))
                hidden.insert(it.key());
            else if (it.value() != QLatin1String("built"))
                colours.insert(it.key(), constructionColour(it.value()));
        }
    m_viewport->setElementColors(colours);
    m_viewport->setLayerState(hidden, m_layerLockedNow);
}

void MainWindow::stopConstruction()
{
    if (m_constructionTimer)
        m_constructionTimer->stop();
    if (m_construction)
        m_construction->setPlaying(false);
    m_constructionSteps.clear();
    if (!m_constructionDate.isValid())
        return;
    m_constructionDate = QDate();
    m_constructionState.clear();
    if (m_construction)
        m_construction->setDate(QDate());
    applyConstruction();
    refreshLayerState(); // the phase filter's colours come back (D234)
}

void MainWindow::playConstruction(bool on)
{
    if (!m_construction)
        return;
    if (!on) {
        m_constructionTimer->stop();
        m_construction->setPlaying(false);
        return;
    }
    if (!loadConstructionTimeline())
        return;
    if (!m_constructionDate.isValid() || m_constructionDate > m_constructionFinish)
        showConstructionDate(m_constructionStart);
    m_constructionPlayFrom = m_constructionDate;
    m_constructionClock.start();
    m_constructionTimer->start();
    m_construction->setPlaying(true);
}

void MainWindow::constructionTick()
{
    // a speed changed while it plays counts from now
    const double speed = m_construction->daysPerSecond();
    if (speed != m_constructionSpeed) {
        m_constructionSpeed = speed;
        m_constructionPlayFrom = m_constructionDate;
        m_constructionClock.restart();
    }
    const QDate date = m_constructionPlayFrom.addDays(qint64(m_constructionClock.elapsed() / 1000.0 * speed));
    showConstructionDate(date);
    if (date > m_constructionFinish)
        playConstruction(false);
}

bool MainWindow::generateConstruction(const QDate& start, bool replace)
{
    const QJsonObject names{{"demolition", tr("Demolition")}, {"foundations", tr("Foundations")}, {"slabs", tr("Slabs")},
        {"frame", tr("Columns and beams")}, {"walls", tr("Walls")}, {"stairs", tr("Stairs and ramps")}, {"roof", tr("Roof")},
        {"openings", tr("Doors, windows and facades")}, {"services", tr("Services")}, {"finishes", tr("Finishes")},
        {"fittings", tr("Furniture and equipment")}};
    const QJsonObject r = editConstruction("generate_construction_schedule",
        {iso(start), compact(QJsonObject{{"replace", replace}, {"names", names}})});
    if (r.value("ok").toBool())
        m_status->showMessage(tr("%n task(s) made. Their days are a first guess.", nullptr, r.value("tasks").toInt()));
    return r.value("ok").toBool();
}

void MainWindow::generateConstructionDialog()
{
    const int have = int(m_construction->tasks().size());
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Schedule from the model"));
    auto* form = new QFormLayout(&dialog);
    auto* start = new QDateEdit(QDate::currentDate(), &dialog);
    start->setCalendarPopup(true);
    form->addRow(tr("Start:"), start);
    if (have)
        form->addRow(new QLabel(tr("This deletes the %n task(s) there are.", nullptr, have), &dialog));
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, &dialog);
    buttons->addButton(have ? tr("Replace") : tr("Create"), QDialogButtonBox::AcceptRole);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() == QDialog::Accepted)
        generateConstruction(start->date(), have > 0);
}

bool MainWindow::importConstruction(const QString& path)
{
    const QJsonObject r = editConstruction("import_construction_schedule", {path});
    if (!r.value("ok").toBool())
        return false;
    m_status->showMessage(tr("%n task(s) imported", nullptr, r.value("tasks").toInt()));
    QStringList notes;
    for (const auto& w : r.value("warnings").toArray())
        notes << w.toString();
    if (const int moved = r.value("moved").toInt())
        notes << tr("%n task(s) start on another date than in the file, because of their links.", nullptr, moved);
    if (!notes.isEmpty() && !m_quiet)
        QMessageBox::information(this, tr("Import schedule"), notes.join(QLatin1Char('\n')));
    return true;
}

void MainWindow::constructionCalendarDialog()
{
    const QJsonObject schedule = m_construction->schedule();
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Working days"));
    auto* layout = new QVBoxLayout(&dialog);
    auto* week = new QHBoxLayout;
    QList<QCheckBox*> days;
    const QJsonArray works = schedule.value("workdays").toArray();
    for (int d = 1; d <= 7; ++d) {
        auto* box = new QCheckBox(QLocale().dayName(d, QLocale::ShortFormat), &dialog);
        box->setChecked(works.isEmpty() ? d < 6 : works.contains(QJsonValue(d)));
        week->addWidget(box);
        days << box;
    }
    layout->addLayout(week);
    layout->addWidget(new QLabel(tr("Holidays:"), &dialog));
    auto* list = new QListWidget(&dialog);
    list->setSelectionMode(QAbstractItemView::ExtendedSelection);
    const auto addDay = [list](const QDate& d) {
        for (int i = 0; i < list->count(); ++i)
            if (list->item(i)->data(Qt::UserRole).toDate() == d)
                return;
        int row = 0;
        while (row < list->count() && list->item(row)->data(Qt::UserRole).toDate() < d)
            ++row;
        auto* item = new QListWidgetItem(QLocale().toString(d, QLocale::LongFormat));
        item->setData(Qt::UserRole, d);
        list->insertItem(row, item);
    };
    for (const auto& h : schedule.value("holidays").toArray())
        addDay(QDate::fromString(h.toString(), Qt::ISODate));
    layout->addWidget(list);
    auto* row = new QHBoxLayout;
    const QDate first = QDate::fromString(schedule.value("start").toString(), Qt::ISODate);
    auto* day = new QDateEdit(first.isValid() ? first : QDate::currentDate(), &dialog);
    day->setCalendarPopup(true);
    auto* add = new QPushButton(tr("Add"), &dialog);
    auto* remove = new QPushButton(tr("Remove"), &dialog);
    add->setAutoDefault(false);
    remove->setAutoDefault(false);
    row->addWidget(day, 1);
    row->addWidget(add);
    row->addWidget(remove);
    layout->addLayout(row);
    connect(add, &QPushButton::clicked, &dialog, [=] { addDay(day->date()); });
    connect(remove, &QPushButton::clicked, &dialog, [list] { qDeleteAll(list->selectedItems()); });
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog);
    layout->addWidget(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    const auto check = [=] {
        bool any = false;
        for (QCheckBox* b : days)
            any = any || b->isChecked();
        buttons->button(QDialogButtonBox::Ok)->setEnabled(any);
    };
    for (QCheckBox* b : days)
        connect(b, &QCheckBox::toggled, &dialog, check);
    if (dialog.exec() != QDialog::Accepted)
        return;
    QJsonArray weekdays, holidays;
    for (int d = 1; d <= 7; ++d)
        if (days[d - 1]->isChecked())
            weekdays.append(d);
    for (int i = 0; i < list->count(); ++i)
        holidays.append(iso(list->item(i)->data(Qt::UserRole).toDate()));
    editConstruction("set_construction_calendar", {compact(weekdays), compact(holidays)});
}

void MainWindow::constructionVideoDialog()
{
    if (!bridge("ffmpeg_state").value("found").toBool()) {
        showError(tr("Construction video"), tr("ffmpeg was not found. Install it (it must be on PATH) or set "
                                               "KIMBIM_FFMPEG to the program, then render again."));
        return;
    }
    QDialog dialog(this);
    dialog.setWindowTitle(tr("Construction video"));
    auto* form = new QFormLayout(&dialog);
    auto* seconds = new QDoubleSpinBox(&dialog);
    seconds->setRange(1, 3600);
    seconds->setDecimals(0);
    seconds->setValue(20);
    seconds->setSuffix(tr(" s"));
    auto* size = new QComboBox(&dialog);
    for (const QSize& s : {QSize(1280, 720), QSize(1920, 1080), QSize(3840, 2160)})
        size->addItem(QStringLiteral("%1 × %2").arg(s.width()).arg(s.height()), s);
    form->addRow(tr("Duration:"), seconds);
    form->addRow(tr("Video size:"), size);
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, &dialog);
    buttons->addButton(tr("Render..."), QDialogButtonBox::AcceptRole);
    form->addRow(buttons);
    connect(buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
    if (dialog.exec() != QDialog::Accepted)
        return;
    const QString out = QFileDialog::getSaveFileName(this, tr("Construction video"), QStringLiteral("construction.mp4"),
        tr("MP4 video (*.mp4);;QuickTime video (*.mov);;WebM video (*.webm)"));
    if (!out.isEmpty())
        renderConstruction(out, seconds->value(), 25, size->currentData().toSize());
}

bool MainWindow::renderConstruction(const QString& out, double seconds, int fps, const QSize& size)
{
    const QJsonObject r = bridge("construction_frames", {QString::number(seconds), QString::number(fps)});
    if (!r.value("ok").toBool()) {
        showError(tr("Construction video"), r.value("error").toString());
        return false;
    }
    const QJsonArray dates = r.value("dates").toArray();
    const QDate before = m_constructionDate;
    playConstruction(false);
    QTemporaryDir folder;
    QProgressDialog progress(tr("Rendering the construction video..."), tr("Cancel"), 0, int(dates.size()), this);
    progress.setWindowModality(Qt::WindowModal);
    progress.setMinimumDuration(m_quiet ? std::numeric_limits<int>::max() : 300);
    int written = 0;
    QString last, lastFile;
    bool good = folder.isValid();
    for (const auto& v : dates) {
        if (!good || progress.wasCanceled())
            break;
        const QString file = folder.filePath(QStringLiteral("frame-%1.png").arg(written, 5, 10, QLatin1Char('0')));
        if (v.toString() == last) {
            good = QFile::copy(lastFile, file);
        } else {
            const QDate date = QDate::fromString(v.toString(), Qt::ISODate);
            showConstructionDate(date);
            QImage image = m_viewport->renderImage(size.width(), size.height());
            good = !image.isNull();
            if (good) {
                drawDay(image, date, m_construction ? m_construction->workOn(date) : QStringList());
                good = image.save(file);
            }
            last = v.toString();
            lastFile = file;
        }
        written += good ? 1 : 0;
        progress.setValue(written);
        QApplication::processEvents(QEventLoop::AllEvents);
    }
    const bool canceled = progress.wasCanceled();
    progress.reset();
    if (before.isValid())
        showConstructionDate(before);
    else
        stopConstruction();
    if (canceled) {
        m_status->showMessage(tr("The video was not made"));
        return false;
    }
    if (!good) {
        showError(tr("Construction video"), tr("A picture of the 3D view could not be made."));
        return false;
    }
    const QJsonObject e = bridge("encode_walkthrough_video", {folder.path(), QString::number(fps), out});
    if (!e.value("ok").toBool()) {
        showError(tr("Construction video"), e.value("error").toString());
        return false;
    }
    m_status->showMessage(tr("Construction video written to %1").arg(QDir::toNativeSeparators(out)));
    return true;
}

} // namespace kimbim
