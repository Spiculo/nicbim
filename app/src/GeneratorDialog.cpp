// SPDX-License-Identifier: GPL-3.0-or-later
#include "GeneratorDialog.h"

#include "CostPanel.h"
#include "Units.h"

#include <QComboBox>
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QListWidget>
#include <QLocale>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPushButton>
#include <QScrollArea>
#include <QSpinBox>
#include <QStyle>
#include <QTabBar>
#include <QTableWidget>
#include <QToolButton>
#include <QVBoxLayout>

#include <cmath>

namespace kimbim {

namespace {

QPointF point(const QJsonValue& v)
{
    return {v.toArray().at(0).toDouble(), v.toArray().at(1).toDouble()};
}

QPolygonF polygon(const QJsonArray& points)
{
    QPolygonF out;
    for (const auto& p : points)
        out << point(p);
    return out;
}

double toSegment(const QPointF& p, const QPointF& a, const QPointF& b)
{
    const QPointF d = b - a;
    const double t = std::clamp(QPointF::dotProduct(p - a, d) / std::max(QPointF::dotProduct(d, d), 1e-9), 0.0, 1.0);
    const QPointF q = p - a - t * d;
    return std::hypot(q.x(), q.y());
}

} // namespace

// ---------------------------------------------------------------- the plan

PlanPreview::PlanPreview(QWidget* parent)
    : QWidget(parent)
{
    setObjectName(QStringLiteral("generatorPreview"));
    setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
}

void PlanPreview::setPlot(const QJsonArray& points, int front)
{
    m_plot = points;
    m_front = front;
    update();
}

void PlanPreview::setFloor(const QJsonObject& floor)
{
    m_floor = floor;
    update();
}

QTransform PlanPreview::view() const
{
    // The street is at the bottom; the building fills the view, or the plot while there is none.
    if (m_plot.size() < 3)
        return {};
    const QPointF a = point(m_plot.at(m_front % m_plot.size())), b = point(m_plot.at((m_front + 1) % m_plot.size()));
    QTransform turn;
    turn.rotateRadians(-std::atan2(b.y() - a.y(), b.x() - a.x()));
    QRectF box = turn.map(polygon(m_plot)).boundingRect();
    if (const QJsonArray walls = m_floor.value("walls").toArray(); !walls.isEmpty()) {
        QPolygonF ends;
        for (const auto& w : walls)
            ends << point(w.toObject().value("p")) << point(w.toObject().value("q"));
        box = turn.map(ends).boundingRect().adjusted(-1.2, -1.2, 1.2, 1.2);
    }
    const double scale = std::min((width() - 24) / box.width(), (height() - 24) / box.height());
    QTransform out;
    out.translate(width() / 2.0, height() / 2.0);
    out.scale(scale, -scale);
    out.translate(-box.center().x(), -box.center().y());
    return turn * out;
}

void PlanPreview::paintEvent(QPaintEvent*)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    p.fillRect(rect(), palette().color(QPalette::Base));
    if (m_plot.size() < 3)
        return;
    const QTransform t = view();
    const double scale = std::hypot(t.m11(), t.m12());
    const QColor ink = palette().color(QPalette::Text);
    QColor faint = ink;
    faint.setAlpha(90);
    const QPolygonF plot = t.map(polygon(m_plot));
    p.setPen(QPen(faint, 1, Qt::DashLine));
    p.drawPolygon(plot);
    p.setPen(QPen(palette().color(QPalette::Highlight), 4));
    p.drawLine(plot.at(m_front % plot.size()), plot.at((m_front + 1) % plot.size()));

    static const QHash<QString, QColor> tints = {{QStringLiteral("living"), QColor(236, 178, 92, 70)},
        {QStringLiteral("room"), QColor(110, 160, 230, 70)}, {QStringLiteral("kitchen"), QColor(230, 120, 100, 70)},
        {QStringLiteral("bath"), QColor(90, 200, 200, 70)}, {QStringLiteral("toilet"), QColor(90, 200, 200, 70)},
        {QStringLiteral("service"), QColor(160, 160, 160, 70)}};
    const QJsonArray rooms = m_floor.value("rooms").toArray();
    for (const auto& r : rooms) {
        QPainterPath area;
        for (const auto& ring : r.toObject().value("outline").toArray()) {
            QPainterPath one;
            one.addPolygon(t.map(polygon(ring.toArray())));
            one.closeSubpath();
            area = area.united(one);
        }
        p.fillPath(area, tints.value(r.toObject().value("kind").toString(), QColor(128, 128, 128, 30)));
    }
    if (const QJsonArray stair = m_floor.value("stair").toArray(); stair.size() == 4) {
        const QPointF a = point(stair.at(0)), b = point(stair.at(1)), c = point(stair.at(2)), d = point(stair.at(3));
        p.setPen(QPen(faint, 1));
        const int steps = std::max(2, int(std::hypot(d.x() - a.x(), d.y() - a.y()) / 0.28));
        for (int i = 0; i <= steps; ++i) {
            const double f = double(i) / steps;
            p.drawLine(t.map(a + f * (d - a)), t.map(b + f * (c - b)));
        }
        p.drawLine(t.map((a + b) / 2), t.map((c + d) / 2));
    }
    const QJsonArray walls = m_floor.value("walls").toArray();
    for (const auto& v : walls) {
        const QJsonObject w = v.toObject();
        p.setPen(QPen(ink, std::max(1.5, w.value("thickness").toDouble() * scale), Qt::SolidLine, Qt::SquareCap));
        p.drawLine(t.map(point(w.value("p"))), t.map(point(w.value("q"))));
    }
    QPolygonF ends;
    for (const auto& v : walls)
        ends << t.map(point(v.toObject().value("p"))) << t.map(point(v.toObject().value("q")));
    const QPointF middle = ends.boundingRect().center();
    for (const auto& v : m_floor.value("openings").toArray()) {
        const QJsonObject o = v.toObject();
        const QJsonObject w = walls.at(o.value("wall").toInt()).toObject();
        const QPointF a = point(w.value("p")), d = point(w.value("q")) - a;
        const QPointF way = d / std::hypot(d.x(), d.y());
        const double half = o.value("width").toDouble() / 2, at = o.value("along").toDouble();
        const QPointF from = t.map(a + (at - half) * way), to = t.map(a + (at + half) * way);
        const double thick = std::max(1.5, w.value("thickness").toDouble() * scale);
        p.setPen(QPen(palette().color(QPalette::Base), thick + 1, Qt::SolidLine, Qt::FlatCap));
        p.drawLine(from, to);
        if (o.value("kind").toString() == QLatin1String("window")) {
            p.setPen(QPen(QColor(80, 160, 230), std::max(1.5, thick * 0.35), Qt::SolidLine, Qt::FlatCap));
            p.drawLine(from, to);
        } else {
            p.setPen(QPen(ink, 1));
            QPointF side(-(to - from).y(), (to - from).x()); // the open leaf
            if (w.value("outer").toBool() && QPointF::dotProduct(side, middle - from) < 0)
                side = -side; // the way in opens to the inside
            p.drawLine(from, from + side);
            p.drawLine(from, to);
        }
    }
    p.setPen(ink);
    QFont small = font();
    small.setPointSizeF(std::max(7.0, font().pointSizeF() - 2));
    p.setFont(small);
    for (const auto& v : rooms) {
        const QJsonObject r = v.toObject();
        const QString area = QStringLiteral("%1 m²").arg(QLocale().toString(r.value("area").toDouble(), 'f', 1));
        QRectF box = t.map(polygon(r.value("outline").toArray().at(0).toArray())).boundingRect().adjusted(3, 3, -3, -3);
        box.moveCenter(t.map(point(r.value("at"))));
        const QString text = r.value("name").toString() + QLatin1Char('\n') + area;
        const QRectF need = p.boundingRect(box, Qt::AlignCenter | Qt::TextWordWrap, text);
        p.drawText(box, Qt::AlignCenter | Qt::TextWordWrap, need.height() <= box.height() + 2 ? text : area);
    }
}

void PlanPreview::mousePressEvent(QMouseEvent* event)
{
    if (m_plot.size() < 3)
        return;
    const QPolygonF plot = view().map(polygon(m_plot));
    int best = -1;
    double least = 10;
    for (int i = 0; i < plot.size(); ++i)
        if (const double d = toSegment(event->position(), plot.at(i), plot.at((i + 1) % plot.size())); d < least) {
            least = d;
            best = i;
        }
    if (best >= 0)
        emit sidePicked(best);
}

// ---------------------------------------------------------------- the dialog

GeneratorDialog::GeneratorDialog(const QJsonObject& defaults, const QJsonObject& last, Generate generate, QWidget* parent)
    : QDialog(parent)
    , m_generate(std::move(generate))
    , m_sitePlot(defaults.value("plot").toArray())
{
    setObjectName(QStringLiteral("generatorDialog"));
    setWindowTitle(tr("Generate building"));
    resize(1120, 720);

    m_options = new QTableWidget(0, 7, this);
    m_options->setObjectName(QStringLiteral("generatorOptions"));
    m_options->setHorizontalHeaderLabels({tr("Option"), tr("Size"), tr("Floor area"), tr("Coverage"), tr("Height"), tr("Cost"), tr("Issues")});
    m_options->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_options->setSelectionMode(QAbstractItemView::SingleSelection);
    m_options->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_options->verticalHeader()->hide();
    m_options->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    m_options->verticalHeader()->setDefaultSectionSize(24);
    m_options->setFixedHeight(180);
    connect(m_options, &QTableWidget::itemSelectionChanged, this, &GeneratorDialog::showOption);
    m_floors = new QTabBar(this);
    m_floors->setObjectName(QStringLiteral("generatorFloors"));
    m_floors->setDrawBase(false);
    m_floors->setExpanding(false);
    m_preview = new PlanPreview(this);
    connect(m_floors, &QTabBar::currentChanged, this, [this](int i) {
        m_preview->setFloor(current().value("floors").toArray().at(i).toObject());
    });
    m_issues = new QListWidget(this);
    m_issues->setObjectName(QStringLiteral("generatorIssues"));
    m_issues->setMaximumHeight(96);
    m_issues->hide();
    m_message = new QLabel(this);
    m_message->setObjectName(QStringLiteral("generatorMessage"));
    m_message->setWordWrap(true);
    m_message->hide();

    auto* right = new QVBoxLayout;
    right->addWidget(m_options);
    right->addWidget(m_message);
    right->addWidget(m_floors);
    right->addWidget(m_preview, 1);
    right->addWidget(m_issues);
    auto* body = new QHBoxLayout;
    body->addWidget(briefPane(defaults));
    body->addLayout(right, 1);

    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, this);
    m_create = buttons->addButton(tr("Create"), QDialogButtonBox::AcceptRole);
    m_create->setObjectName(QStringLiteral("generatorCreate"));
    connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    auto* layout = new QVBoxLayout(this);
    layout->addLayout(body, 1);
    layout->addWidget(buttons);

    connect(m_preview, &PlanPreview::sidePicked, this, [this](int side) {
        if (!m_sitePlot.isEmpty())
            m_front->setCurrentIndex(side);
    });
    QJsonObject start = defaults.value("defaults").toObject();
    for (const char* key : {"outer_type", "inner_type", "slab_type"})
        start.insert(QLatin1String(key), defaults.value(QLatin1String(key)));
    start.insert("rooms", QJsonArray{QJsonObject{{"name", tr("Living room")}, {"area", 24}, {"count", 1}}, QJsonObject{{"name", tr("Kitchen")}, {"area", 8}, {"count", 1}},
        QJsonObject{{"name", tr("Bedroom")}, {"area", 12}, {"count", 2}}, QJsonObject{{"name", tr("Bathroom")}, {"area", 4.5}, {"count", 1}}});
    start.insert("plot", QJsonObject{{"width", 12.0}, {"depth", 30.0}});
    for (auto it = last.begin(); it != last.end(); ++it)
        start.insert(it.key(), it.value());
    setBrief(start);
    clearOptions();
}

QWidget* GeneratorDialog::briefPane(const QJsonObject& defaults)
{
    auto* pane = new QWidget;
    m_form = new QFormLayout(pane);
    m_form->setContentsMargins(0, 0, 8, 0);
    m_form->setFieldGrowthPolicy(QFormLayout::AllNonFixedFieldsGrow);
    const auto name = [](QWidget* w, const char* id) { w->setObjectName(QLatin1String(id)); };
    const auto changed = [this] { clearOptions(); };
    const auto combo = [&](const char* id) {
        auto* c = new QComboBox;
        name(c, id);
        connect(c, &QComboBox::currentIndexChanged, this, changed);
        return c;
    };
    const auto length = [&](const char* id, double low, double high, const QString& none = QString()) {
        auto* s = new LengthSpinBox;
        name(s, id);
        s->setRange(low, high);
        s->setSpecialValueText(none);
        connect(s, &QDoubleSpinBox::valueChanged, this, changed);
        return s;
    };
    const auto whole = [&](const char* id, int low, int high) {
        auto* s = new QSpinBox;
        name(s, id);
        s->setRange(low, high);
        connect(s, &QSpinBox::valueChanged, this, changed);
        return s;
    };
    const auto number = [&](const char* id, double high, const QString& suffix, const QString& none = QString()) {
        auto* s = new QDoubleSpinBox;
        name(s, id);
        s->setRange(0, high);
        s->setDecimals(1);
        s->setSuffix(suffix);
        s->setSpecialValueText(none);
        connect(s, &QDoubleSpinBox::valueChanged, this, changed);
        return s;
    };
    m_kind = combo("generatorKind");
    m_kind->addItem(tr("House"), QStringLiteral("house"));
    m_kind->addItem(tr("Apartments"), QStringLiteral("apartments"));
    connect(m_kind, &QComboBox::currentIndexChanged, this, &GeneratorDialog::kindChanged);
    m_storeys = whole("generatorStoreys", 1, 3);
    m_perFloor = whole("generatorPerFloor", 1, 2);
    m_height = length("generatorFloorHeight", 2.2, 6);
    m_form->addRow(tr("Building:"), m_kind);
    m_form->addRow(tr("Storeys:"), m_storeys);
    m_form->addRow(tr("Dwellings per floor:"), m_perFloor);
    m_form->addRow(tr("Floor height:"), m_height);

    m_rooms = new QTableWidget(0, 3);
    name(m_rooms, "generatorRooms");
    m_rooms->setHorizontalHeaderLabels({tr("Room"), tr("Area (m²)"), tr("Count")});
    m_rooms->verticalHeader()->hide();
    m_rooms->horizontalHeader()->setSectionResizeMode(0, QHeaderView::Stretch);
    m_rooms->setColumnWidth(1, 72);
    m_rooms->setColumnWidth(2, 56);
    m_rooms->verticalHeader()->setDefaultSectionSize(24);
    m_rooms->setFixedHeight(156);
    connect(m_rooms, &QTableWidget::itemChanged, this, changed);
    auto* add = new QToolButton;
    add->setText(QStringLiteral("+"));
    add->setToolTip(tr("Add a room"));
    name(add, "generatorAddRoom");
    connect(add, &QToolButton::clicked, this, [this] {
        addRoom(tr("Bedroom"), 10, 1);
        m_rooms->editItem(m_rooms->item(m_rooms->rowCount() - 1, 0));
    });
    auto* remove = new QToolButton;
    remove->setText(QStringLiteral("−"));
    remove->setToolTip(tr("Remove the room"));
    connect(remove, &QToolButton::clicked, this, [this] {
        if (m_rooms->currentRow() >= 0)
            m_rooms->removeRow(m_rooms->currentRow());
        clearOptions();
    });
    auto* tools = new QHBoxLayout;
    tools->addWidget(add);
    tools->addWidget(remove);
    tools->addStretch(1);
    m_form->addRow(m_rooms);
    m_form->addRow(tools);

    m_width = length("generatorPlotWidth", 4, 500);
    m_depth = length("generatorPlotDepth", 4, 500);
    m_front = combo("generatorFront");
    for (int i = 0; i < m_sitePlot.size(); ++i) {
        const QPointF d = point(m_sitePlot.at((i + 1) % m_sitePlot.size())) - point(m_sitePlot.at(i));
        m_front->addItem(QStringLiteral("%1 · %2").arg(i + 1).arg(m_width->textFromValue(std::hypot(d.x(), d.y()))));
    }
    connect(m_front, &QComboBox::currentIndexChanged, this, &GeneratorDialog::showPlot);
    connect(m_width, &QDoubleSpinBox::valueChanged, this, &GeneratorDialog::showPlot);
    connect(m_depth, &QDoubleSpinBox::valueChanged, this, &GeneratorDialog::showPlot);
    m_form->addRow(tr("Plot width:"), m_width);
    m_form->addRow(tr("Plot depth:"), m_depth);
    m_form->addRow(tr("Street side:"), m_front);
    m_form->setRowVisible(m_width, m_sitePlot.isEmpty());
    m_form->setRowVisible(m_depth, m_sitePlot.isEmpty());
    m_form->setRowVisible(m_front, !m_sitePlot.isEmpty());
    m_setFront = length("generatorSetbackFront", 0, 100);
    m_setSide = length("generatorSetbackSide", 0, 100);
    m_setBack = length("generatorSetbackBack", 0, 100);
    m_windows = length("generatorWindowDistance", 0, 50);
    const QString none = tr("No limit");
    m_maxHeight = length("generatorMaxHeight", 0, 100, none);
    m_coverage = number("generatorCoverage", 100, QStringLiteral(" %"), none);
    m_ratio = number("generatorFloorRatio", 1000, QStringLiteral(" %"), none);
    m_form->addRow(tr("Front setback:"), m_setFront);
    m_form->addRow(tr("Side setbacks:"), m_setSide);
    m_form->addRow(tr("Back setback:"), m_setBack);
    m_form->addRow(tr("Windows to boundary:"), m_windows);
    m_windows->setToolTip(tr("Least distance from a side with windows to the plot boundary"));
    m_form->addRow(tr("Maximum height:"), m_maxHeight);
    m_form->addRow(tr("Maximum coverage:"), m_coverage);
    m_form->addRow(tr("Maximum floor area:"), m_ratio);
    m_ratio->setToolTip(tr("Of the plot area"));

    m_roof = combo("generatorRoof");
    m_roof->addItem(tr("Flat"), QStringLiteral("flat"));
    m_roof->addItem(tr("Gable"), QStringLiteral("gable"));
    m_roof->addItem(tr("Hip"), QStringLiteral("hip"));
    m_pitch = number("generatorPitch", 60, QStringLiteral("°"));
    m_pitch->setMinimum(1);
    m_form->addRow(tr("Roof:"), m_roof);
    m_form->addRow(tr("Pitch:"), m_pitch);
    connect(m_roof, &QComboBox::currentIndexChanged, this, [this] { m_form->setRowVisible(m_pitch, m_roof->currentIndex() > 0); });
    m_outer = combo("generatorOuter");
    m_inner = combo("generatorInner");
    m_slab = combo("generatorSlab");
    for (const auto& t : defaults.value("wall_types").toArray())
        for (QComboBox* c : {m_outer, m_inner})
            c->addItem(t.toObject().value("name").toString(), t.toObject().value("guid").toString());
    for (const auto& t : defaults.value("slab_types").toArray())
        m_slab->addItem(t.toObject().value("name").toString(), t.toObject().value("guid").toString());
    m_form->addRow(tr("Outside walls:"), m_outer);
    m_form->addRow(tr("Inside walls:"), m_inner);
    m_form->addRow(tr("Slabs:"), m_slab);

    auto* scroll = new QScrollArea;
    scroll->setWidget(pane);
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_run = new QPushButton(tr("Generate"));
    name(m_run, "generatorRun");
    connect(m_run, &QPushButton::clicked, this, &GeneratorDialog::generate);
    auto* side = new QWidget;
    auto* column = new QVBoxLayout(side);
    column->setContentsMargins(0, 0, 0, 0);
    column->addWidget(scroll, 1);
    column->addWidget(m_run);
    side->setFixedWidth(330);
    return side;
}

void GeneratorDialog::addRoom(const QString& name, double area, int count)
{
    const int row = m_rooms->rowCount();
    m_rooms->insertRow(row);
    m_rooms->setItem(row, 0, new QTableWidgetItem(name));
    auto* size = new QTableWidgetItem;
    size->setData(Qt::EditRole, area);
    m_rooms->setItem(row, 1, size);
    auto* many = new QTableWidgetItem;
    many->setData(Qt::EditRole, count);
    m_rooms->setItem(row, 2, many);
}

void GeneratorDialog::setBrief(const QJsonObject& b)
{
    m_filling = true;
    const auto pick = [](QComboBox* c, const QJsonValue& v) {
        if (const int i = c->findData(v.toString()); i >= 0)
            c->setCurrentIndex(i);
    };
    pick(m_kind, b.value("kind"));
    kindChanged();
    m_storeys->setValue(b.value("storeys").toInt(1));
    m_perFloor->setValue(b.value("per_floor").toInt(2));
    m_height->setValue(b.value("floor_height").toDouble(3));
    m_rooms->setRowCount(0);
    for (const auto& r : b.value("rooms").toArray())
        addRoom(r.toObject().value("name").toString(), r.toObject().value("area").toDouble(), r.toObject().value("count").toInt(1));
    m_width->setValue(b.value("plot").toObject().value("width").toDouble(12));
    m_depth->setValue(b.value("plot").toObject().value("depth").toDouble(30));
    m_front->setCurrentIndex(std::min(b.value("front").toInt(), m_front->count() - 1));
    m_setFront->setValue(b.value("setback_front").toDouble());
    m_setSide->setValue(b.value("setback_side").toDouble());
    m_setBack->setValue(b.value("setback_back").toDouble());
    m_windows->setValue(b.value("window_distance").toDouble());
    m_maxHeight->setValue(b.value("max_height").toDouble());
    m_coverage->setValue(b.value("max_coverage").toDouble());
    m_ratio->setValue(b.value("max_floor_ratio").toDouble());
    pick(m_roof, b.value("roof"));
    m_form->setRowVisible(m_pitch, m_roof->currentIndex() > 0);
    m_pitch->setValue(b.value("pitch").toDouble(25));
    pick(m_outer, b.value("outer_type"));
    pick(m_inner, b.value("inner_type"));
    pick(m_slab, b.value("slab_type"));
    m_filling = false;
}

QJsonObject GeneratorDialog::brief() const
{
    QJsonArray rooms;
    for (int i = 0; i < m_rooms->rowCount(); ++i)
        if (const QString name = m_rooms->item(i, 0)->text().trimmed(); !name.isEmpty())
            rooms.append(QJsonObject{{"name", name}, {"area", m_rooms->item(i, 1)->data(Qt::EditRole).toDouble()},
                {"count", std::max(1, m_rooms->item(i, 2)->data(Qt::EditRole).toInt())}});
    QJsonObject b{{"kind", m_kind->currentData().toString()}, {"storeys", m_storeys->value()}, {"per_floor", m_perFloor->value()},
        {"floor_height", m_height->value()}, {"rooms", rooms}, {"setback_front", m_setFront->value()}, {"setback_side", m_setSide->value()},
        {"setback_back", m_setBack->value()}, {"window_distance", m_windows->value()}, {"max_height", m_maxHeight->value()},
        {"max_coverage", m_coverage->value()}, {"max_floor_ratio", m_ratio->value()}, {"roof", m_roof->currentData().toString()},
        {"pitch", m_pitch->value()}, {"outer_type", m_outer->currentData().toString()}, {"inner_type", m_inner->currentData().toString()},
        {"slab_type", m_slab->currentData().toString()},
        {"names", QJsonObject{{"corridor", tr("Corridor")}, {"landing", tr("Landing")}, {"level", tr("Level")}, {"roof", tr("Roof")}}}};
    if (m_sitePlot.isEmpty())
        b.insert("plot", QJsonObject{{"width", m_width->value()}, {"depth", m_depth->value()}});
    else
        b.insert("front", std::max(0, m_front->currentIndex()));
    return b;
}

void GeneratorDialog::kindChanged()
{
    const bool flats = m_kind->currentIndex() == 1;
    m_form->setRowVisible(m_perFloor, flats);
    m_storeys->setMaximum(flats ? 10 : 3);
}

void GeneratorDialog::showPlot()
{
    const double w = m_width->value(), d = m_depth->value();
    const QJsonArray typed{QJsonArray{0.0, 0.0}, QJsonArray{w, 0.0}, QJsonArray{w, d}, QJsonArray{0.0, d}};
    m_preview->setPlot(m_sitePlot.isEmpty() ? typed : m_sitePlot, m_sitePlot.isEmpty() ? 0 : std::max(0, m_front->currentIndex()));
}

void GeneratorDialog::clearOptions()
{
    if (m_filling || !m_create)
        return;
    m_found = {};
    m_options->setRowCount(0);
    m_message->hide();
    showPlot();
    showOption();
}

void GeneratorDialog::generate()
{
    clearOptions();
    const QJsonObject r = m_generate(brief());
    if (!r.value("ok").toBool()) {
        m_message->setText(r.value("error").toString());
        m_message->show();
        return;
    }
    m_found = r.value("options").toArray();
    const bool rules = r.value("rules").toInt() > 0;
    m_options->setRowCount(int(m_found.size()));
    for (int i = 0; i < m_found.size(); ++i) {
        const QJsonObject o = m_found.at(i).toObject();
        const auto cell = [&](int column, const QString& text, const QString& tip = QString()) {
            auto* item = new QTableWidgetItem(text);
            item->setToolTip(tip);
            if (column)
                item->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
            m_options->setItem(i, column, item);
            return item;
        };
        const auto metres = [this](double v) { return m_width->textFromValue(v); };
        cell(0, QString::number(i + 1));
        cell(1, QStringLiteral("%1 × %2").arg(metres(o.value("width").toDouble()), metres(o.value("depth").toDouble())));
        cell(2, QStringLiteral("%1 m²").arg(QLocale().toString(o.value("floor_area").toDouble(), 'f', 1)));
        cell(3, QStringLiteral("%1 %").arg(QLocale().toString(o.value("coverage").toDouble(), 'f', 1)));
        cell(4, metres(o.value("height").toDouble()));
        const int unpriced = o.value("unpriced").toInt();
        const double cost = o.value("cost").toDouble();
        cell(5, cost > 0 ? CostPanel::money(cost, o.value("currency").toString()) + (unpriced ? QStringLiteral(" *") : QString()) : QStringLiteral("—"),
            unpriced ? tr("%n type(s) without a price", nullptr, unpriced) : QString());
        const int errors = o.value("errors").toInt() + int(o.value("notes").toArray().size()), warnings = o.value("warnings").toInt();
        auto* issues = cell(6, !rules && !errors ? QStringLiteral("—") : errors || warnings ? tr("%1 errors, %2 warnings").arg(errors).arg(warnings) : tr("None"));
        if (errors || warnings)
            issues->setIcon(style()->standardIcon(errors ? QStyle::SP_MessageBoxCritical : QStyle::SP_MessageBoxWarning));
    }
    m_options->selectRow(0);
}

QJsonObject GeneratorDialog::current() const
{
    const QModelIndexList rows = m_options->selectionModel()->selectedRows();
    return rows.isEmpty() ? QJsonObject() : m_found.at(rows.first().row()).toObject();
}

int GeneratorDialog::option() const
{
    return current().value("id").toInt(-1);
}

void GeneratorDialog::showOption()
{
    if (!m_create)
        return;
    const QJsonObject o = current();
    const QJsonArray floors = o.value("floors").toArray();
    const int at = std::max(0, m_floors->currentIndex());
    {
        const QSignalBlocker block(m_floors);
        while (m_floors->count() > floors.size())
            m_floors->removeTab(m_floors->count() - 1);
        while (m_floors->count() < floors.size())
            m_floors->addTab(tr("Floor %1").arg(m_floors->count() + 1));
        m_floors->setCurrentIndex(std::min(at, int(floors.size()) - 1));
    }
    m_floors->setVisible(floors.size() > 1);
    m_preview->setFloor(floors.isEmpty() ? QJsonObject() : floors.at(std::max(0, m_floors->currentIndex())).toObject());
    m_issues->clear();
    for (const auto& note : o.value("notes").toArray())
        new QListWidgetItem(style()->standardIcon(QStyle::SP_MessageBoxCritical), note.toString(), m_issues);
    for (const auto& v : o.value("issues").toArray()) {
        const QString severity = v.toObject().value("severity").toString();
        new QListWidgetItem(style()->standardIcon(severity == QLatin1String("error") ? QStyle::SP_MessageBoxCritical
                                    : severity == QLatin1String("warning")          ? QStyle::SP_MessageBoxWarning
                                                                                    : QStyle::SP_MessageBoxInformation),
            v.toObject().value("message").toString(), m_issues);
    }
    m_issues->setVisible(m_issues->count() > 0);
    m_create->setEnabled(!o.isEmpty());
}

} // namespace kimbim
