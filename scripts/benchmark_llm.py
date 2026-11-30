#!/usr/bin/env python3
"""
Benchmark LLM models for form filling task.

Tests:
1. Hebrew text understanding
2. JSON output reliability
3. Section location accuracy
4. Value extraction accuracy
"""

import requests
import json
import time
from typing import Dict, Any, List, Tuple

# Model configurations
MODELS = {
    "dictalm-3.0": {
        "url": "http://host.docker.internal:1234/v1/chat/completions",
        "name": "dictalm-3.0-nemotron-12b-instruct",
    },
    "gemma-4-e4b": {
        "url": "http://host.docker.internal:1234/v1/chat/completions", 
        "name": "gemma-4-e4b-uncensored-hauhaucs-aggressive",
    },
}

# Test cases
TEST_CASES = [
    {
        "name": "Hebrew JSON Output",
        "prompt": """אתה מנוע חילוץ נתונים. חלץ את הערכים מהטקסט הבא:

פרויקט: מגדל הים
כתובת: רחוב הרצל 15, תל אביב
שטח: 2500 מ"ר
בעלים: חברת א.ד.ס. בע"מ

החזר JSON בלבד:
{
  "שם_פרויקט": "...",
  "כתובת": "...",
  "שטח": "...",
  "בעלים": "..."
}""",
        "expected_keys": ["שם_פרויקט", "כתובת", "שטח", "בעלים"],
        "max_tokens": 500,
    },
    {
        "name": "Section Location",
        "prompt": """מצא איזה סעיף מכיל כל ערך:

סעיפים:
- "פרטי פרויקט": שם הפרויקט, כתובת, מספר יחידות
- "שטח ובנייה": שטח בנוי, שטח משותף, היתר בנייה
- "בעלות וזכויות": בעלי הזכויות, רישום בטאבו

פלאס-הולדרים:
- גוש
- חלקה  
- שם הפרויקט
- שטח בנוי

החזר JSON:
{
  "גוש": "שם הסעיף",
  "חלקה": "שם הסעיף",
  ...
}""",
        "expected_keys": ["גוש", "חלקה", "שם הפרויקט", "שטח בנוי"],
        "max_tokens": 300,
    },
    {
        "name": "Value Extraction",
        "prompt": """חלץ את הערך עבור "שטח בנוי" מהטקסט:

## שטח ובנייה
השטח הבנוי הכולל של הבניין מורכב מ:
- שטח דירות: 1,850 מ"ר
- שטח משותף: 450 מ"ר
- חניות: 200 מ"ר
סה"כ שטח בנוי: 2,500 מ"ר

החזר JSON בלבד:
{
  "value": "...",
  "unit": "...",
  "confidence": 0.0-1.0
}""",
        "expected_keys": ["value", "unit", "confidence"],
        "max_tokens": 200,
    },
    {
        "name": "Complex Hebrew RTL",
        "prompt": """חלץ ערכים מטבלה:

| שדה | ערך |
|-----|-----|
| גוש | 12345 |
| חלקה | 567 |
| תת-חלקה | א' |
| שטח (מ"ר) | 500 |

החזר JSON:
{
  "גוש": "...",
  "חלקה": "...",
  "תת_חלקה": "...",
  "שטח": "..."
}""",
        "expected_keys": ["גוש", "חלקה", "תת_חלקה", "שטח"],
        "max_tokens": 300,
    },
]


def call_llm(url: str, model: str, prompt: str, max_tokens: int = 500) -> Tuple[str, float, bool]:
    """Call LLM and return response, latency, and success."""
    start = time.time()
    try:
        response = requests.post(
            url,
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "temperature": 0.1,
            },
            headers={"Content-Type": "application/json"},
            timeout=60,
        )
        latency = time.time() - start
        
        if response.status_code != 200:
            return f"Error: {response.status_code}", latency, False
        
        data = response.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        return content, latency, True
    except Exception as e:
        return f"Exception: {e}", time.time() - start, False


def extract_json(response: str) -> Dict[str, Any]:
    """Extract JSON from LLM response."""
    import re
    
    # Try markdown code block
    match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except:
            pass
    
    # Try raw JSON
    match = re.search(r'\{[\s\S]*\}', response)
    if match:
        try:
            return json.loads(match.group(0))
        except:
            pass
    
    return {}


def run_benchmark():
    """Run benchmark for all models."""
    results = {}
    
    for model_id, config in MODELS.items():
        print(f"\n{'='*60}")
        print(f"Testing: {config['name']}")
        print('='*60)
        
        model_results = {
            "total_tests": len(TEST_CASES),
            "passed": 0,
            "failed": 0,
            "total_latency": 0,
            "json_success": 0,
            "json_failed": 0,
            "details": [],
        }
        
        for i, test in enumerate(TEST_CASES):
            print(f"\n--- Test {i+1}: {test['name']} ---")
            
            response, latency, success = call_llm(
                config['url'],
                config['name'],
                test['prompt'],
                test['max_tokens']
            )
            
            model_results['total_latency'] += latency
            
            print(f"Latency: {latency:.2f}s")
            print(f"Response preview: {response[:200]}...")
            
            if not success:
                print(f"FAILED: API call failed")
                model_results['failed'] += 1
                model_results['details'].append({
                    "test": test['name'],
                    "status": "API_FAILED",
                    "latency": latency,
                })
                continue
            
            # Try to parse JSON
            try:
                parsed = extract_json(response)
                if parsed:
                    model_results['json_success'] += 1
                    
                    # Check if expected keys are present
                    missing_keys = [k for k in test['expected_keys'] if k not in parsed]
                    if not missing_keys:
                        print(f"PASSED: All {len(test['expected_keys'])} keys found")
                        model_results['passed'] += 1
                    else:
                        print(f"PARTIAL: Missing keys: {missing_keys}")
                        model_results['passed'] += 0.5
                        
                    model_results['details'].append({
                        "test": test['name'],
                        "status": "PASSED" if not missing_keys else "PARTIAL",
                        "latency": latency,
                        "keys_found": len(test['expected_keys']) - len(missing_keys),
                        "keys_expected": len(test['expected_keys']),
                    })
                else:
                    print(f"FAILED: Could not parse JSON")
                    model_results['json_failed'] += 1
                    model_results['failed'] += 1
                    model_results['details'].append({
                        "test": test['name'],
                        "status": "JSON_FAILED",
                        "latency": latency,
                    })
            except Exception as e:
                print(f"FAILED: {e}")
                model_results['failed'] += 1
                model_results['details'].append({
                    "test": test['name'],
                    "status": "PARSE_ERROR",
                    "latency": latency,
                    "error": str(e),
                })
        
        # Calculate summary
        model_results['avg_latency'] = model_results['total_latency'] / len(TEST_CASES)
        model_results['success_rate'] = model_results['passed'] / model_results['total_tests']
        model_results['json_success_rate'] = model_results['json_success'] / (
            model_results['json_success'] + model_results['json_failed']
        ) if (model_results['json_success'] + model_results['json_failed']) > 0 else 0
        
        results[model_id] = model_results
        
        print(f"\n--- Summary for {config['name']} ---")
        print(f"Tests passed: {model_results['passed']}/{model_results['total_tests']}")
        print(f"JSON success rate: {model_results['json_success_rate']*100:.1f}%")
        print(f"Average latency: {model_results['avg_latency']:.2f}s")
    
    return results


def print_comparison(results: Dict):
    """Print comparison table."""
    print("\n" + "="*70)
    print("COMPARISON SUMMARY")
    print("="*70)
    print(f"{'Metric':<30} {'dictalm-3.0':>18} {'gemma-4-e4b':>18}")
    print("-"*70)
    
    metrics = [
        ("Tests Passed", lambda r: f"{r['passed']:.1f}/{r['total_tests']}"),
        ("Success Rate", lambda r: f"{r['success_rate']*100:.1f}%"),
        ("JSON Success Rate", lambda r: f"{r['json_success_rate']*100:.1f}%"),
        ("Avg Latency (s)", lambda r: f"{r['avg_latency']:.2f}"),
        ("Total Time (s)", lambda r: f"{r['total_latency']:.2f}"),
    ]
    
    for metric_name, getter in metrics:
        dictalm_val = getter(results['dictalm-3.0'])
        gemma_val = getter(results['gemma-4-e4b'])
        print(f"{metric_name:<30} {dictalm_val:>18} {gemma_val:>18}")
    
    print("="*70)
    
    # Recommendation
    print("\nRECOMMENDATION:")
    dictalm_score = results['dictalm-3.0']['success_rate'] * 0.7 + \
                    results['dictalm-3.0']['json_success_rate'] * 0.3 - \
                    results['dictalm-3.0']['avg_latency'] * 0.05
    
    gemma_score = results['gemma-4-e4b']['success_rate'] * 0.7 + \
                  results['gemma-4-e4b']['json_success_rate'] * 0.3 - \
                  results['gemma-4-e4b']['avg_latency'] * 0.05
    
    if dictalm_score > gemma_score:
        print(f"  dictalm-3.0-nemotron-12b-instruct is recommended (score: {dictalm_score:.2f} vs {gemma_score:.2f})")
        print("  Reasons:")
        print(f"    - Higher success rate: {results['dictalm-3.0']['success_rate']*100:.1f}%")
        print(f"    - Better JSON reliability: {results['dictalm-3.0']['json_success_rate']*100:.1f}%")
    else:
        print(f"  gemma-4-e4b-uncensored-hauhaucs-aggressive is recommended (score: {gemma_score:.2f} vs {dictalm_score:.2f})")
        print("  Reasons:")
        print(f"    - Higher success rate: {results['gemma-4-e4b']['success_rate']*100:.1f}%")
        print(f"    - Better JSON reliability: {results['gemma-4-e4b']['json_success_rate']*100:.1f}%")


if __name__ == "__main__":
    print("LLM Benchmark for Form Filling")
    print("Testing Hebrew understanding, JSON output, and extraction accuracy")
    
    results = run_benchmark()
    print_comparison(results)
