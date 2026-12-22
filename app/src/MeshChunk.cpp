// SPDX-License-Identifier: GPL-3.0-or-later
#include "MeshChunk.h"

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstring>

#include "PythonEngine.h"

namespace kimbim {

namespace {

bool fail(QString* error, const QString& msg)
{
    if (error)
        *error = msg;
    return false;
}

std::vector<uint32_t> toOffsets(const QJsonArray& a)
{
    std::vector<uint32_t> out;
    out.reserve(a.size());
    for (const auto& v : a)
        out.push_back(uint32_t(v.toInteger(-1)));
    return out;
}

} // namespace

std::optional<MeshChunk> MeshChunk::parse(const QByteArray& metaJson, const QByteArray& verts,
    const QByteArray& tris, QString* error, const QByteArray& colors)
{
    QJsonParseError pe;
    const QJsonObject meta = QJsonDocument::fromJson(metaJson, &pe).object();
    if (pe.error != QJsonParseError::NoError) {
        fail(error, QStringLiteral("mesh chunk metadata is not JSON: %1").arg(pe.errorString()));
        return std::nullopt;
    }
    MeshChunk c;
    for (const auto& g : meta.value("guids").toArray())
        c.guids << g.toString();
    for (const auto& t : meta.value("types").toArray())
        c.types << t.toString();
    c.voff = toOffsets(meta.value("voff").toArray());
    c.toff = toOffsets(meta.value("toff").toArray());

    const size_t n = size_t(c.guids.size());
    if (c.types.size() != c.guids.size() || c.voff.size() != n + 1 || c.toff.size() != n + 1) {
        fail(error, QStringLiteral("mesh chunk: element counts disagree"));
        return std::nullopt;
    }
    if (verts.size() % (3 * sizeof(float)) || tris.size() % (3 * sizeof(uint32_t))) {
        fail(error, QStringLiteral("mesh chunk: vertex or triangle data is not whole triples"));
        return std::nullopt;
    }
    c.verts.resize(size_t(verts.size()) / sizeof(float));
    std::memcpy(c.verts.data(), verts.constData(), size_t(verts.size()));
    c.tris.resize(size_t(tris.size()) / sizeof(uint32_t));
    std::memcpy(c.tris.data(), tris.constData(), size_t(tris.size()));

    const uint32_t nv = uint32_t(c.vertexCount()), nt = uint32_t(c.triangleCount());
    for (size_t i = 0; i < n; ++i) {
        if (c.voff[i] > c.voff[i + 1] || c.toff[i] > c.toff[i + 1]) {
            fail(error, QStringLiteral("mesh chunk: offsets are not increasing"));
            return std::nullopt;
        }
    }
    if (c.voff.front() != 0 || c.toff.front() != 0 || c.voff.back() != nv || c.toff.back() != nt) {
        fail(error, QStringLiteral("mesh chunk: offsets do not match the data (%1 vertices, %2 triangles)").arg(nv).arg(nt));
        return std::nullopt;
    }
    for (uint32_t idx : c.tris) {
        if (idx >= nv) {
            fail(error, QStringLiteral("mesh chunk: triangle index %1 out of range (%2 vertices)").arg(idx).arg(nv));
            return std::nullopt;
        }
    }
    for (const auto& row : meta.value("palette").toArray()) {
        const QJsonArray a = row.toArray();
        if (a.size() != 4 && a.size() != 7) {
            fail(error, QStringLiteral("mesh chunk: a palette row is not [r, g, b, transparency(, texture, w, h)]"));
            return std::nullopt;
        }
        Surface s{float(a[0].toDouble()), float(a[1].toDouble()), float(a[2].toDouble()),
            float(std::clamp(a[3].toDouble(), 0.0, 1.0))};
        if (a.size() == 7) { // D96: a textured surface
            s.texture = a[4].toString();
            s.texW = float(std::max(a[5].toDouble(1.0), 1e-3));
            s.texH = float(std::max(a[6].toDouble(1.0), 1e-3));
        }
        c.palette.push_back(s);
    }
    if (!colors.isEmpty()) {
        if (size_t(colors.size()) != size_t(nt) * sizeof(uint16_t)) {
            fail(error, QStringLiteral("mesh chunk: %1 face colours for %2 triangles").arg(colors.size() / 2).arg(nt));
            return std::nullopt;
        }
        c.faceColors.resize(nt);
        std::memcpy(c.faceColors.data(), colors.constData(), size_t(colors.size()));
        for (uint16_t k : c.faceColors) {
            if (k != kNoColor && k >= c.palette.size()) {
                fail(error, QStringLiteral("mesh chunk: face colour %1 out of range (%2 colours)").arg(k).arg(c.palette.size()));
                return std::nullopt;
            }
        }
    }
    // W14.3: repeated local geometry arrives once per group plus per-instance world transforms. Expand
    // the instances into the world-space arrays here, so ElementBatch, ElementOwner, picking, hiding
    // and the section helpers keep their per-element ranges and need no special case.
    const QJsonArray instanceRows = meta.value("instances").toArray();
    if (!instanceRows.isEmpty()) {
        struct InstanceSpec {
            int group = -1;
            QString guid;
            std::array<double, 16> matrix{};
        };
        std::vector<InstanceSpec> instances;
        for (const auto& row : instanceRows) {
            if (!row.isObject()) {
                fail(error, QStringLiteral("mesh chunk: an instance is not an object"));
                return std::nullopt;
            }
            const QJsonObject o = row.toObject();
            const int group = o.value("group").toInt(-1);
            if (group < 0 || group >= int(c.guids.size())) {
                fail(error, QStringLiteral("mesh chunk: instance group %1 out of range").arg(group));
                return std::nullopt;
            }
            const QJsonArray m = o.value("matrix").toArray();
            if (m.size() != 16) {
                fail(error, QStringLiteral("mesh chunk: an instance matrix needs 16 numbers"));
                return std::nullopt;
            }
            const QString guid = o.value("guid").toString();
            if (guid.isEmpty()) {
                fail(error, QStringLiteral("mesh chunk: an instance needs a guid"));
                return std::nullopt;
            }
            InstanceSpec spec;
            spec.group = group;
            spec.guid = guid;
            for (int k = 0; k < 16; ++k) {
                if (!m.at(k).isDouble()) {
                    fail(error, QStringLiteral("mesh chunk: an instance matrix needs 16 numbers"));
                    return std::nullopt;
                }
                spec.matrix[size_t(k)] = m.at(k).toDouble();
            }
            instances.push_back(spec);
        }
        for (const auto& inst : instances) {
            const size_t g = size_t(inst.group);
            const uint32_t v0 = c.voff[g], v1 = c.voff[g + 1];
            const uint32_t t0 = c.toff[g], t1 = c.toff[g + 1];
            const uint32_t baseVertex = uint32_t(c.verts.size() / 3);
            const uint32_t baseTriangle = uint32_t(c.tris.size() / 3);
            std::vector<uint32_t> groupTris(c.tris.begin() + std::ptrdiff_t(3 * t0),
                c.tris.begin() + std::ptrdiff_t(3 * t1));
            const double* m = inst.matrix.data();
            for (uint32_t v = v0; v < v1; ++v) {
                const double x = c.verts[3 * size_t(v) + 0];
                const double y = c.verts[3 * size_t(v) + 1];
                const double z = c.verts[3 * size_t(v) + 2];
                c.verts.push_back(float(m[0] * x + m[1] * y + m[2] * z + m[3]));
                c.verts.push_back(float(m[4] * x + m[5] * y + m[6] * z + m[7]));
                c.verts.push_back(float(m[8] * x + m[9] * y + m[10] * z + m[11]));
            }
            for (uint32_t idx : groupTris) {
                if (idx < v0 || idx >= v1) {
                    fail(error, QStringLiteral("mesh chunk: an instance triangle is outside its group"));
                    return std::nullopt;
                }
                c.tris.push_back(baseVertex + (idx - v0));
            }
            if (!c.faceColors.empty()) {
                c.faceColors.insert(c.faceColors.end(),
                    c.faceColors.begin() + std::ptrdiff_t(t0),
                    c.faceColors.begin() + std::ptrdiff_t(t1));
            }
            const QString type = c.types.at(int(g));
            c.guids << inst.guid;
            c.types << type;
            c.voff.push_back(baseVertex + (v1 - v0));
            c.toff.push_back(baseTriangle + (t1 - t0));
        }
        if (c.voff.size() != size_t(c.elementCount()) + 1
            || c.toff.size() != size_t(c.elementCount()) + 1
            || c.voff.back() != uint32_t(c.vertexCount())
            || c.toff.back() != uint32_t(c.triangleCount())) {
            fail(error, QStringLiteral("mesh chunk: instance expansion broke the element ranges"));
            return std::nullopt;
        }
        for (uint32_t idx : c.tris) {
            if (idx >= uint32_t(c.vertexCount())) {
                fail(error, QStringLiteral("mesh chunk: instance triangle index out of range"));
                return std::nullopt;
            }
        }
        if (!c.faceColors.empty() && c.faceColors.size() != size_t(c.triangleCount())) {
            fail(error, QStringLiteral("mesh chunk: instance face colours do not match the triangles"));
            return std::nullopt;
        }
    }
    return c;
}

bool fetchElementMeshes(PythonEngine& py, const QStringList& guids, MeshChunk* out, bool* none, QString* error)
{
    QList<QByteArray> parts;
    const QString list = QString::fromUtf8(QJsonDocument(QJsonArray::fromStringList(guids)).toJson(QJsonDocument::Compact));
    if (!py.callParts("mesh_elements", {list}, &parts, none, error))
        return false;
    if (*none)
        return true;
    if (parts.size() != 3 && parts.size() != 4)
        return fail(error, QStringLiteral("mesh_elements returned %1 parts, expected 3 or 4").arg(parts.size()));
    auto chunk = MeshChunk::parse(parts[0], parts[1], parts[2], error, parts.size() == 4 ? parts[3] : QByteArray());
    if (!chunk)
        return false;
    *out = std::move(*chunk);
    return true;
}

bool fetchObjectPreview(PythonEngine& py, const QString& key, const QJsonObject& params, MeshChunk* out,
    QString* error, const QString& version)
{
    QList<QByteArray> parts;
    bool none = false;
    const QString values = QString::fromUtf8(QJsonDocument(params).toJson(QJsonDocument::Compact));
    if (!py.callParts("object_preview", {key, values, version}, &parts, &none, error))
        return false;
    if (none) { // the values don't build: ask why
        const QJsonObject why = py.callJson("object_preview_error", {key, values, version}).object();
        const QString reason = why.value("error").toString();
        return fail(error, reason.isEmpty() ? QCoreApplication::translate("kimbim::ObjectSettingsDialog", "The object could not be previewed") : reason);
    }
    if (parts.size() != 3 && parts.size() != 4)
        return fail(error, QStringLiteral("object_preview returned %1 parts, expected 3 or 4").arg(parts.size()));
    auto chunk = MeshChunk::parse(parts[0], parts[1], parts[2], error, parts.size() == 4 ? parts[3] : QByteArray());
    if (!chunk)
        return false;
    *out = std::move(*chunk);
    return true;
}

bool fetchDraftPreview(PythonEngine& py, const QJsonObject& draft, const QJsonObject& values, MeshChunk* out, QString* error)
{
    QList<QByteArray> parts;
    bool none = false;
    const QString text = QString::fromUtf8(QJsonDocument(draft).toJson(QJsonDocument::Compact));
    const QString given = QString::fromUtf8(QJsonDocument(values).toJson(QJsonDocument::Compact));
    if (!py.callParts("draft_preview", {text, given}, &parts, &none, error))
        return false;
    if (none) { // the draft or the values don't build: ask why
        const QJsonObject why = py.callJson("draft_preview_error", {text, given}).object();
        const QString reason = why.value("error").toString();
        return fail(error, reason.isEmpty() ? QCoreApplication::translate("kimbim::ObjectEditorDialog", "The object could not be previewed") : reason);
    }
    if (parts.size() != 3 && parts.size() != 4)
        return fail(error, QStringLiteral("draft_preview returned %1 parts, expected 3 or 4").arg(parts.size()));
    auto chunk = MeshChunk::parse(parts[0], parts[1], parts[2], error, parts.size() == 4 ? parts[3] : QByteArray());
    if (!chunk)
        return false;
    *out = std::move(*chunk);
    return true;
}

bool fetchMeshChunk(PythonEngine& py, int maxElements, MeshChunk* out, bool* done, QString* error)
{
    *done = false;
    QList<QByteArray> parts;
    bool isNone = false;
    if (!py.callParts("next_mesh_chunk", {QString::number(maxElements)}, &parts, &isNone, error))
        return false;
    if (isNone) {
        *done = true;
        return true;
    }
    if (parts.size() != 3 && parts.size() != 4)
        return fail(error, QStringLiteral("next_mesh_chunk returned %1 parts, expected 3 or 4").arg(parts.size()));
    auto chunk = MeshChunk::parse(parts[0], parts[1], parts[2], error, parts.size() == 4 ? parts[3] : QByteArray());
    if (!chunk)
        return false;
    *out = std::move(*chunk);
    return true;
}

} // namespace kimbim
