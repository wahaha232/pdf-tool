# >>> [地端] L3 | tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062521-parse_gs_version/gsver.py
import re

def parse_gs_version(text):
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    
    match = re.search(r'\d+\.\d+(\.\d+)?', text)
    if not match:
        raise ValueError("No version found")
    
    version_str = match.group(0)
    parts = version_str.split('.')
    if len(parts) == 2:
        return (int(parts[0]), int(parts[1]), 0)
    elif len(parts) == 3:
        return (int(parts[0]), int(parts[1]), int(parts[2]))

# Example usage:
# print(parse_gs_version("10.08.0"))  # Output: (10, 8, 0)
# print(parse_gs_version("GPL Ghostscript 10.08.0 (2026-09-30)\nCopyright..."))  # Output: (10, 8, 0)
# print(parse_gs_version("9.56"))  # Output: (9, 56, 0)
# print(parse_gs_version("  10.02.1\r\n"))  # Output: (10, 2, 1)
# print(parse_gs_version("no version"))  # Raises ValueError
# <<< [地端]
