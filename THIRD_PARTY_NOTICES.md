# Third-party acknowledgements — video skills

Last reviewed: 2026-12-25.

UACP thanks the individuals, research teams, and maintainers whose work makes the
`video-transcripts` and `video-understanding` workflows possible. These skills
and the optional `media.py` orchestration helper are UACP-authored integration
code and guidance, not copies of the projects listed below. This change does not
vendor their source code, binaries, datasets, model checkpoints, or services.

## Providers, libraries, and models

| Project / contributor | Role | Upstream terms and source |
| --- | --- | --- |
| [Firecrawl MCP](https://github.com/firecrawl/firecrawl-mcp-server) — Firecrawl and MCP maintainers, including vrknetha (named in its license) | Optional transcript and web retrieval, including Alexandria where available | [MCP server MIT license](https://github.com/firecrawl/firecrawl-mcp-server/blob/main/LICENSE); [hosted service terms](https://www.firecrawl.dev/terms-of-service). API/data-provider terms are separate from the MCP code license. |
| [YouTube](https://www.youtube.com/) — YouTube and individual video/caption creators | Authorized caption source and transcript panel | [YouTube terms](https://www.youtube.com/t/terms); creator and other applicable rights remain separate. |
| [FFmpeg and FFprobe](https://ffmpeg.org/) — FFmpeg developers and contributors | Local media probing, clipping, and frame extraction | [FFmpeg licensing information](https://ffmpeg.org/legal.html) (generally LGPL-2.1-or-later; GPL-enabled builds and other components can have different requirements). Review the selected build before redistribution. |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — SYSTRAN and contributors | Optional audio transcription API | [MIT license](https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE), copyright 2023 SYSTRAN. |
| [Whisper](https://github.com/openai/whisper) — OpenAI and Whisper research authors | Original speech-recognition model underlying faster-whisper | [MIT license](https://github.com/openai/whisper/blob/main/LICENSE), copyright 2022 OpenAI; review the particular checkpoint and any conversion or fine-tune terms. |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) — SYSTRAN and OpenNMT authors | Inference engine used by faster-whisper | [MIT license](https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE); preserve both upstream copyright notices if redistributing. |
| [Qwen3-VL](https://github.com/QwenLM/Qwen3-VL) — Qwen team, Alibaba | Candidate visual analysis model | [Apache-2.0 repository license](https://github.com/QwenLM/Qwen3-VL/blob/main/LICENSE); verify the selected model, quantization, and any derivative licenses. |
| [LM Studio](https://lmstudio.ai/) — Element Labs, Inc. | Optional local vision-enabled host | [App terms](https://lmstudio.ai/app-terms) and [image-input documentation](https://lmstudio.ai/docs/python/llm-prediction/image-input). The app and any separately installed SDK/model have their own terms. |
| [MultiVSR](https://github.com/Sindhu-Hegde/multivsr) — K R Prajwal, Sindhu Hegde, Andrew Zisserman, Visual Geometry Group, University of Oxford | Candidate multilingual visual speech recognition | [Oxford project](https://www.robots.ox.ac.uk/~vgg/research/multivsr/). No explicit general-purpose license for the repository code and checkpoints was verified in this review; source availability is not a grant of permission. Confirm applicable code, weights, preprocessing, and dataset terms with upstream before integration or redistribution. |
| [SyncNet](https://github.com/joonson/syncnet_python) — Joon Son Chung and Andrew Zisserman | Upstream face-track preprocessing referenced by MultiVSR (not directly included in UACP) | [Upstream MIT-style license](https://github.com/joonson/syncnet_python/blob/master/LICENSE.md), copyright 2016-present Joon Son Chung; review any model or other bundled dependency terms separately. |
| [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) — Helsinki-NLP, Jörg Tiedemann, Santhosh Thottingal, and contributors | Candidate machine translation | [MIT code license](https://github.com/Helsinki-NLP/Opus-MT/blob/master/LICENSE); [upstream model notices](https://github.com/Helsinki-NLP/OPUS-MT-train/blob/master/models/README.md) identify CC BY 4.0 for those resources. Verify every selected language-pair checkpoint and its attribution/terms. |

## Research citations

- K R Prajwal, Sindhu Hegde, and Andrew Zisserman. *Scaling Multilingual Visual Speech Recognition.* ICASSP, 2025, pp. 1–5. [Paper and project](https://www.robots.ox.ac.uk/~vgg/publications/2025/Prajwal25/).
- Alec Radford, Jong Wook Kim, Tao Xu, Greg Brockman, Christine McLeavey, and Ilya Sutskever. *Robust Speech Recognition via Large-Scale Weak Supervision.* ICML, 2023. [Paper](https://proceedings.mlr.press/v202/radford23a.html).
- Shuai Bai et al. *Qwen3-VL Technical Report.* 2025. [Full author list and citation](https://github.com/QwenLM/Qwen3-VL#citation).
- Jörg Tiedemann and Santhosh Thottingal. *OPUS-MT – Building open translation services for the World.* EAMT, 2020. [Paper](https://aclanthology.org/2020.eamt-1.61/).
- Joon Son Chung and Andrew Zisserman. *Out of time: automated lip sync in the wild.* Workshop on Multi-view Lip-reading, ACCV, 2016. [Upstream paper citation](https://github.com/joonson/syncnet_python#publications).

## Distribution and future integrations

The UACP [MIT license](LICENSE) applies to UACP's own code, not third-party
software, hosted services, model weights, datasets, or video content. Mention
of a project is not an endorsement, affiliation, or a claim of redistribution
rights. At the time of this change the external backends are optional and
separately provisioned; their complete dependency trees are not fixed by UACP.

For any future vendoring, packaging, model download, or alternate provider:

- Record the exact release, commit or model identifier, author/provider,
  authoritative source, license, and any use restrictions.
- Preserve all applicable upstream copyright, license, NOTICE, and attribution
  files; include source or source offers when required by the selected license.
- Review model and data licenses independently of source-code licenses, and the
  service terms and media creator's rights independently of software licenses.
- Do not distribute or integrate components without confirmed permissions.
  Update this document for newly selected providers and retained source.
- Keep source-specific credit, provider, and caption/transcription provenance in
  video analysis outputs. Do not imply that a transcript is free to republish.

This notice records the video workflow's named upstream projects, not a complete
license audit of all existing UACP integrations or any user's installed packages.
