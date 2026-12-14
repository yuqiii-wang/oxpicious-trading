"""server_cluster.llm.data_definitions — typed payloads crossing
the host's module boundaries (repo convention: pydantic BaseModels):
the OpenAI chat-completions shapes (chat_api), the host's management
payloads (admin: model status, segmentation, the dummy controls), the
Jev decision shapes (jev_api), the OCR transcription shapes (ocr_api),
the PDF-parse shapes (pdf_parse_api) and the request-scheduler job and
result shapes (batching_api)."""
from .admin import (
    ControlRequest, ControlResponse, HealthResponse, LoadOffloadResult,
    ModelStatus, ModelStatusList, SegmentRequest, SegmentResponse,
    StatsResponse,
)
from .batching_api import (
    OcrImageJob, OcrTranscript, SegmentJob, SegmentResult,
    SystemOneQuestionJob, SystemOneRead,
)
from .chat_api import (
    ChatChunk, ChatChoice, ChatCompletionEnvelope, ChatCompletionRequest,
    ChatMessage, ChoiceMessage, DeltaMessage, ImageContentNotSupported,
    StreamOptions, Usage, error_body, new_completion_id,
)
from .jev_api import (
    ChoiceAnswer, NoulAnswer, ScoreAnswer, SystemOneQuestion,
    SystemOneRequest,
)
from .pdf_parse_api import (
    PdfLayoutBlock, PdfParsePageResult, PdfParseRequest, PdfParseResponse,
)

__all__ = [
    "ChatChunk", "ChatChoice", "ChatCompletionEnvelope",
    "ChatCompletionRequest", "ChatMessage", "ChoiceAnswer", "ChoiceMessage",
    "ControlRequest", "ControlResponse", "DeltaMessage",
    "HealthResponse", "ImageContentNotSupported", "LoadOffloadResult",
    "ModelStatus", "ModelStatusList", "NoulAnswer", "OcrImageJob",
    "OcrTranscript", "PdfLayoutBlock", "PdfParsePageResult",
    "PdfParseRequest", "PdfParseResponse", "ScoreAnswer", "SegmentJob",
    "SegmentRequest", "SegmentResponse", "SegmentResult",
    "StatsResponse", "StreamOptions", "SystemOneQuestion",
    "SystemOneQuestionJob", "SystemOneRead", "SystemOneRequest", "Usage",
    "error_body", "new_completion_id",
]
