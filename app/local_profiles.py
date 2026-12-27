"""Static local text profiles. Hub routing names are never authority to access a provider."""
from dataclasses import dataclass
import json
import re


@dataclass(frozen=True)
class Profile:
    name: str
    model: str
    context: int
    mib: int
    port: int
    revision: str
    ollama: bool

    @property
    def scope(self):
        return "fast" if self.context<32768 else "both"


# These names refer to DIRECT inference services only, never the public hub resolver.
# Different Dory loop counts require distinct server profiles, despite sharing bytes.
DIRECT = {
    # Explicit alias of a dedicated 32K local server, not an AI Hub profile.
    "granite42":("granite-4.2-3b-q6-k",32768,3200),
    "dory-fast":("dory2-4b-fast-32k",32768,3100),
    "dory-balanced":("dory2-4b-balanced-32k",32768,3100),
    "dory-deep":("dory2-4b-deep-32k",32768,3100),
    "bienenelfe":("bienenelfe-1-1-75b-32k",32768,20320),
    "compact":("qwen4-35b-a3b-strata-compact",32768,15500),
    "gemma-e4":("gemma-4-e4b-it-q6_k",4096,6750),
    "gemma-12":("gemma-4-12b-it-qat-ud-q4_k_xl",4096,6410),
    "qwen-small":("chat-default",4096,512),
    "localai-oss":("b1-openai-gpt-oss-20b-mxfp4-localai",4096,13160),
}
# Fixed num_ctx profiles. Each profile is pinned to one local instance and digest.
OLLAMA = {
    "ollama-granite32":("hermes-granite4.1-32k:latest",32768,5100),
    "ollama-granite64":("hermes-granite4.1-64k:latest",65536,5100),
    "ollama-ministral":("ministral-3:8b-reasoning",32768,8620),
    "ollama-gemma12":("gemma4-hermes:12b",65536,7040),
    "ollama-gemma12-qat":("gemma4-hermes-qat:12b",65536,6420),
    "ollama-gemma-e4":("gemma4-e4b:64k",65536,5090),
    "ollama-qwen":("qwen3.6:35b-a3b",8192,13050),
    "ollama-clarifier":("heimdal-clarifier-qwen:latest",4096,945),
}


# No implicit num_ctx. Require a running local instance with a provable window.
LOADED = {
    "ollama-oss":("gpt-oss:latest",13160),
    "ollama-deepseek":("deepseek-coder:6.7b",3650),
    "ollama-deepseek-v2":("DeepSeek-Coder-V2:latest",8490),
    "ollama-devstral":("devstral-small-2:latest",14480),
    "ollama-gemma12-base":("gemma4:12b",7040),
    "ollama-gemma12-it":("gemma4:12b-it-qat",6420),
    "ollama-gemma26":("gemma4:26b",17160),
    "ollama-e4-gguf":("hf.co/ggml-org/gemma-4-E4B-it-GGUF:Q4_K_M",5090),
    "ollama-granite":("granite4.1:8b",5100),
    "ollama-granite-gguf":("hf.co/ibm-granite/granite-4.1-8b-GGUF:Q4_K_M",5100),
    "ollama-llama31":("llama3.1:8b",4590),
    "ollama-qwen15":("qwen2.5:1.5b",945),
    "ollama-coder7":("qwen2.5-coder:7b",4470),
    "ollama-coder14":("qwen2.5-coder:14b",8580),
    "ollama-qwen3":("qwen3:latest",4990),
    "ollama-qwen3-coder":("hf.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF:UD-Q4_K_XL",16850),
    "ollama-qwen35":("qwen3.5:9b",6290),
    "ollama-qwen36":("qwen3.6:27b",16620),
    "ollama-qwen36-moe":("hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-IQ3_S",13050),
}


def catalog_path(profile):
    if not profile.ollama:
        return "/v1/models"
    return "/api/ps" if profile.name in LOADED else "/api/tags"


def profiles(raw):
    if len(raw)>8192:
        raise ValueError()
    items=json.loads(raw)
    if not isinstance(items,list) or not 1<=len(items)<=8:
        raise ValueError()
    active={}
    for row in items:
        if not isinstance(row,dict) or not isinstance(row.get("profile"),str):
            raise ValueError()
        name=row["profile"]
        required={"profile","port","revision"}
        if name in LOADED:
            required.add("context")
        if set(row)!=required:
            raise ValueError()
        port,revision=row["port"],row["revision"]
        if (not isinstance(name,str) or name in active or type(port) is not int
                or not isinstance(revision,str) or not re.fullmatch("[0-9a-f]{64}",revision)):
            raise ValueError()
        ollama=name in OLLAMA or name in LOADED
        if ollama:
            if port not in (11434,11435,11436):
                raise ValueError()
        elif name not in DIRECT or not 1024<=port<=65535 or port in (8787,11434,11435,11436):
            raise ValueError()
        if name in LOADED:
            context=row["context"]
            if type(context) is not int or context not in (4096,8192,32768,65536):
                raise ValueError()
            tag,mib=LOADED[name]
            active[name]=Profile(name,tag,context,mib,port,revision,True)
        else:
            active[name]=Profile(name,*(OLLAMA if ollama else DIRECT)[name],port,revision,ollama)
    return active


def verify(profile, data):
    if profile.ollama:
        rows=[m for m in data["models"] if m.get("name")==profile.model]
        if (len(rows)!=1 or rows[0].get("digest")!=profile.revision or
                any(rows[0].get(k) for k in ("remote_host","remote_model","remote"))):
            raise ValueError()
        if profile.name in LOADED:
            context=rows[0].get("context_length")
            if type(context) is not int or context<profile.context:
                raise ValueError()
    else:
        rows=data["data"]
        # Do not let a mixed control plane masquerade as a dedicated engine.
        if (not isinstance(rows,list) or not 1<=len(rows)<=128 or
            any(r.get("owned_by")=="b1-ai-hub" or set(r)&{"preferred_runtime","runtimes","resolved_model"}
                for r in rows)):
            raise ValueError()
        matches=[r for r in rows if r.get("id")==profile.model]
        if len(matches)!=1:
            raise ValueError()
        from .model_context import capacity
        return capacity(matches[0],profile.context,4096 if profile.context==4096 else 32768)
    return profile.context
