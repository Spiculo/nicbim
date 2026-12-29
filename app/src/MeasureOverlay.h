// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <AIS_InteractiveObject.hxx>
#include <QString>
#include <QVector>

#include "MeasureTool.h"

namespace kimbim {

// The measure tool's path in a view (D79): the segments, a dashed closing edge from three points,
// a dot on every point and the readout beside the last one. Drawn over the model (topmost layer),
// display only.
class MeasureOverlay : public AIS_InteractiveObject {
public:
    MeasureOverlay(QVector<MeasurePoint> path, QString label);
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override;
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const int) override {}

private:
    QVector<MeasurePoint> m_path;
    QString m_label;
};

// Lines and labels over the model (D396): the members' force diagrams. Display only, like the above.
class DiagramOverlay : public AIS_InteractiveObject {
public:
    struct Label {
        MeasurePoint at;
        QString text;
    };
    // `outline`: the diagrams' curves; `hatch`: pairs of points from the member to its curve.
    DiagramOverlay(QVector<QVector<MeasurePoint>> outline, QVector<MeasurePoint> hatch, QVector<Label> labels);
    void Compute(const Handle(PrsMgr_PresentationManager)&, const Handle(Prs3d_Presentation)& prs, const int) override;
    void ComputeSelection(const Handle(SelectMgr_Selection)&, const int) override {}

private:
    QVector<QVector<MeasurePoint>> m_outline;
    QVector<MeasurePoint> m_hatch;
    QVector<Label> m_labels;
};

} // namespace kimbim
