# Token Mode Implementation Summary

## Overview
Successfully implemented a comprehensive token mode selector system with three profiles (Quick, Standard, Deep) that controls both input context building and output generation limits throughout the entire RAG pipeline.

## Key Features Implemented

### 1. Token Profiles
```python
TOKEN_PROFILES = {
    "Quick": {
        "input_budget": 3000,
        "output_budget": 1500,
        "reserve": 800
    },
    "Standard": {
        "input_budget": 12000,
        "output_budget": 3000,
        "reserve": 1500
    },
    "Deep": {
        "input_budget": 40000,
        "output_budget": 10000,
        "reserve": 2500
    }
}
```

### 2. UI Components Added
- **Token Mode Selector**: Three radio buttons (Quick, Standard, Deep) in the chat panel
- **Status Bar Integration**: Shows current mode and budgets
- **Event Handling**: `on_token_mode_change()` method for real-time updates

### 3. Core Functionality

#### Context Building (`build_adaptive_context`)
- Updated to accept `reserve` parameter
- Calculates effective chunk budget: `chunk_budget = input_budget - reserve`
- Enhanced logging: `[CONTEXT] Mode=Deep input=40,000 reserve=2,500 -> chunk_budget=37,500; output=10,000`
- Removed hardcoded 1000 token reserve

#### LLM Client Integration
- **Constructor**: Added `token_profile` parameter
- **Model Creation**: All providers (Azure, OpenAI, Anthropic, Gemini) use `output_budget`
- **Streaming**: Updated all streaming methods to use token profile limits
- **Non-streaming**: Model instances created with `max_tokens=output_budget`

#### Retry Logic
- Added `@retry_with_backoff` decorator with exponential backoff + jitter
- Handles 429/503 errors automatically
- Configurable retry parameters (max_retries=3, base_delay=1, max_delay=30)

### 4. Pipeline Integration

#### Context Building Calls Updated
1. **Advanced Pipeline**: `build_adaptive_context(chunks, user_message, token_profile["input_budget"], reserve=token_profile["reserve"])`
2. **Unified RAG Chain**: `build_adaptive_context(chunks, query, token_profile["input_budget"], reserve=token_profile["reserve"])`

#### LLM Client Instantiation
- Updated to pass current token profile: `LLMClient(api_key, model_id, model_key=model_key, token_profile=token_profile)`

### 5. Logging Enhancements
- Mode change logging: `[TOKEN_MODE] Changed to Deep mode: input=40,000 reserve=2,500 -> chunk_budget=37,500; output=10,000`
- Context building logging: `[CONTEXT] Universal pipeline: included N chunks, used X/Y input tokens; reserve Z`
- Request start logging: `[CONTEXT] Mode=Deep input=40,000 reserve=2,500 -> chunk_budget=37,500; output=10,000`

## Usage

### Switching Modes
1. Select desired mode using radio buttons (Quick/Standard/Deep)
2. Status bar updates immediately showing current budgets
3. All subsequent requests use the selected profile

### Default Behavior
- **Default Mode**: Standard
- **Fallback**: Uses Standard profile if mode not found
- **Legacy Support**: Hardcoded values marked as "Legacy" for backward compatibility

## Safety Features

### Reserve Calculation
- **Dynamic Reserve**: `reserve = max(reserve, int(0.05 * input_budget))`
- **Chunk Budget**: `chunk_budget = input_budget - reserve`
- **Protection**: Reserve protects room for system/user prompts and guardrails

### Error Handling
- **Retry Logic**: Automatic retry for rate limits (429/503)
- **Graceful Fallback**: Falls back to Standard mode on errors
- **Logging**: Comprehensive error logging with context

## Technical Details

### Provider-Specific Implementations
- **Azure OpenAI**: `max_tokens=output_budget`
- **OpenAI**: `max_tokens=output_budget`
- **Anthropic**: `max_tokens=output_budget` and `max_tokens_to_sample=output_budget`
- **Gemini**: `max_output_tokens=output_budget`

### Streaming Support
- All streaming methods updated to use token profile limits
- Maintains real-time response generation
- Consistent with non-streaming limits

## Benefits

1. **Predictable Costs**: Clear token budgets prevent unexpected API costs
2. **Flexible Performance**: Quick mode for fast responses, Deep mode for comprehensive analysis
3. **Safety Margins**: Reserve tokens protect against prompt overflow
4. **Reliability**: Retry logic handles transient API issues
5. **Transparency**: Clear logging shows exactly how tokens are used

## Testing

The implementation includes:
- Token profile validation
- Context building with different budgets
- LLM client integration
- UI component functionality
- Error handling and retry logic

All changes maintain backward compatibility while adding the new token mode functionality. 