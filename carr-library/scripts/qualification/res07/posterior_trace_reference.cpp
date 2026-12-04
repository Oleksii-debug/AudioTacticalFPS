// SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
// SPDX-License-Identifier: Apache-2.0
// SYNTHETIC reconstruction contract only: no model, weights or native CLI run.
// The two functions below are copied verbatim from NVIDIA/NeMo-Speech.cpp
// abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8:
// src/asr/diar/diar_pipeline.cpp:341-384 and app/diarize.cpp:31-63.
#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <iostream>
#include <string>
#include <vector>
#include "res07_posterior_trace.h"
namespace fs = std::filesystem;
namespace nemo_speech::asr {
struct DiarSegment { double t0, t1; int speaker; };
struct DiarSegmentationCfg {
    float onset = 0.641f, offset = 0.561f;
    double pad_onset = 0.229, pad_offset = 0.079;
    double min_duration_on = 0.511, min_duration_off = 0.296;
};
struct DiarizationResult {
    std::vector<DiarSegment> segments;
    std::vector<float> frame_probabilities;
    int64_t frame_probs_start = 0, frame_count = 3000;
    int num_speakers = 4;
    double seconds_per_frame = static_cast<double>(0.01f), audio_duration = 30.0;
};
std::vector<DiarSegment> diar_segments_from_probs(
    const float*, int64_t, int, double, const DiarSegmentationCfg&);
}
using nemo_speech::asr::DiarSegment;
using nemo_speech::asr::DiarSegmentationCfg;
std::string json_escape(const std::string&) {
    throw std::logic_error("Synthetic fixture permits only the unchanged RTTM path");
}

std::vector<DiarSegment>
nemo_speech::asr::diar_segments_from_probs(
    const float* probs, int64_t n_frames, int n_spk, double sec_per_frame,
    const DiarSegmentationCfg& cfg) {
    std::vector<DiarSegment> out;
    const int64_t n = n_frames;
    const double total = n * sec_per_frame;
    for (int s = 0; s < n_spk; s++) {
        // 1. Onset/offset hysteresis + edge padding.
        std::vector<std::pair<double, double>> segs;
        bool active = false;
        int64_t start = 0;
        for (int64_t f = 0; f < n; f++) {
            const float p = probs[f * n_spk + s];
            if (!active && p > cfg.onset) {
                active = true;
                start = f;
            } else if (active && p < cfg.offset) {
                active = false;
                segs.emplace_back(
                    std::max(0.0, start * sec_per_frame - cfg.pad_onset),
                    std::min(total, f * sec_per_frame + cfg.pad_offset));
            }
        }
        if (active)
            segs.emplace_back(std::max(0.0, start * sec_per_frame - cfg.pad_onset), total);

        // 2. Fill short gaps, 3. drop short segments (pyannote binarize order).
        std::vector<std::pair<double, double>> merged;
        for (const auto& sg : segs) {
            if (!merged.empty() && sg.first - merged.back().second < cfg.min_duration_off)
                merged.back().second = std::max(merged.back().second, sg.second);
            else
                merged.push_back(sg);
        }
        for (const auto& sg : merged)
            if (sg.second - sg.first >= cfg.min_duration_on)
                out.push_back({sg.first, sg.second, s});
    }
    std::sort(out.begin(), out.end(), [](const DiarSegment& a, const DiarSegment& b) {
        return a.t0 < b.t0;
    });
    return out;
}
std::string
render_result(
    const nemo_speech::asr::DiarizationResult& result, const std::string& format,
    const fs::path& input, const std::string& recording_id) {
    std::string rendered;
    for (size_t i = 0; i < result.segments.size(); ++i) {
        const auto& segment = result.segments[i];
        char line[512];
        if (format == "rttm") {
            std::snprintf(
                line, sizeof(line), "SPEAKER %s 1 %.3f %.3f <NA> <NA> speaker_%d <NA> <NA>\n",
                recording_id.c_str(), segment.t0, segment.t1 - segment.t0, segment.speaker + 1);
        } else if (format == "json") {
            if (i == 0)
                rendered =
                    "{\n  \"file\": \"" + json_escape(input.string()) + "\",\n  \"segments\": [";
            std::snprintf(
                line, sizeof(line), "%s\n    {\"start\": %.3f, \"end\": %.3f, \"speaker\": %d}",
                i ? "," : "", segment.t0, segment.t1, segment.speaker + 1);
        } else {
            std::snprintf(
                line, sizeof(line), "%.3f\t%.3f\tspeaker %d\n", segment.t0, segment.t1,
                segment.speaker + 1);
        }
        rendered += line;
    }
    if (format == "json") {
        if (result.segments.empty())
            rendered = "{\n  \"file\": \"" + json_escape(input.string()) + "\",\n  \"segments\": [";
        rendered += !result.segments.empty() ? "\n  ]\n}\n" : "]\n}\n";
    }
    return rendered;
}

int main(int argc, char** argv) {
    try {
        const std::string mode = argc > 1 ? argv[1] : "default";
        nemo_speech::asr::DiarizationResult result;
        DiarSegmentationCfg cfg;
        result.frame_probabilities.assign(result.frame_count * result.num_speakers, 0.01f);
        for (int f = 0; f < result.frame_count; ++f) {
            result.frame_probabilities[f * 4] = (f >= 40 && f < 90) ? 0.9f : 0.01f;
            result.frame_probabilities[f * 4 + 1] = (f >= 60 && f < 105) ? 0.8f : 0.01f;
            result.frame_probabilities[f * 4 + 2] = (f >= 160 && f < 180) ? 0.6f : 0.01f;
            result.frame_probabilities[f * 4 + 3] = f == 200 ? 0.9f : 0.01f;
        }
        result.frame_probabilities[0] = -0.0f;
        result.frame_probabilities[4] = cfg.onset;
        result.frame_probabilities[8] = cfg.offset;
        if (mode == "variant") { cfg.onset = cfg.offset = 0.5f; cfg.min_duration_on = 0.1; }
        if (mode == "ties") {
            for (int f = 0; f < result.frame_count; ++f)
                result.frame_probabilities[f * 4 + 1] = result.frame_probabilities[f * 4];
        }
        if (mode == "short-matrix") result.frame_probabilities.pop_back();
        if (mode == "frame-cap") result.frame_count = 4097;
        if (mode == "channel-cap") result.num_speakers = 9;
        if (mode == "compacted") result.frame_probs_start = 1;
        if (mode == "nan") result.frame_probabilities[0] = std::numeric_limits<float>::quiet_NaN();
        if (mode == "negative") result.frame_probabilities[0] = -0.01f;
        if (mode == "infinite-time") result.seconds_per_frame = std::numeric_limits<double>::infinity();
        if (mode == "duration-cap") result.audio_duration = 31.0;
        res07_trace::Context context{std::string(64, 'b'), std::string(64, 'c'), std::string(64, 'a')};
        if (mode == "identity") context.model_sha256 = "../foreign";
        const std::string trace = res07_trace::render(result, cfg, context);
        result.segments = nemo_speech::asr::diar_segments_from_probs(
            result.frame_probabilities.data(), result.frame_count, result.num_speakers,
            result.seconds_per_frame, cfg);
        std::cout << trace << "--RTTM--\n"
                  << render_result(result, "rttm", fs::path("synthetic.wav"), "synthetic");
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << "\n";
        return 2;
    }
}
