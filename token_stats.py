def init_token_counter():
    return {"prompt": 0, "candidates": 0, "total": 0}

def add_usage(counter: dict, usage_metadata):
    if not usage_metadata:
        return
    counter["prompt"] += (getattr(usage_metadata, "prompt_token_count", 0) or 0)
    counter["candidates"] += (getattr(usage_metadata, "candidates_token_count", 0) or 0)
    counter["total"] += (getattr(usage_metadata, "total_token_count", 0) or 0)


def print_start(counter: dict):
    print(f"[TOKENS START] prompt={counter['prompt']} candidates={counter['candidates']} total={counter['total']}")

def print_end(counter: dict):
    print(f"[TOKENS ENDE ] prompt={counter['prompt']} candidates={counter['candidates']} total={counter['total']}")

USD_PER_INPUT_TOKEN = 0.10 / 1_000_000      # $0.0000001 aktuellen Preise von Google AI für 1mio Input Tokens
USD_PER_OUTPUT_TOKEN = 0.40 / 1_000_000     # $0.0000004

'''
def print_costs(counter: dict, usd_to_eur: float = 0.86):
    cost_prompt_usd = counter["prompt"] * USD_PER_INPUT_TOKEN
    cost_out_usd = counter["candidates"] * USD_PER_OUTPUT_TOKEN
    cost_total_usd = cost_prompt_usd + cost_out_usd

    print(
        f"Token-Kosten (USD): input=${cost_prompt_usd:.5f} "
        f"output=${cost_out_usd:.5f} total=${cost_total_usd:.5f}"
    )
    print(
        f"Token-Kosten (EUR): input=€{cost_prompt_usd*usd_to_eur:.5f} "
        f"output=€{cost_out_usd*usd_to_eur:.5f} total=€{cost_total_usd*usd_to_eur:.5f}"
    )


'''
