# >>> [地端] L4 | tmp/projects/PDF_TOOL_cloud-904ffc2e/20261028062538-sanitize_output_name/fname.py
def sanitize_output_name(name):
    if not isinstance(name, str):
        raise TypeError("Input must be a string")
    
    if not name:
        return "output"
    
    # Replace invalid characters with _
    sanitized_name = ''.join('_' if ord(char) < 32 or char in '<>:"/\\|?*' else char for char in name)
    
    # Remove trailing spaces and dots
    sanitized_name = sanitized_name.rstrip('. ')
    
    # Check for reserved names
    reserved_names = {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)} | {'CON', 'PRN', 'AUX', 'NUL'}
    main_name = sanitized_name.split('.')[0].upper()
    if main_name in reserved_names:
        sanitized_name = f"_{sanitized_name}"
    
    # Return "output" if the result is an empty string
    return "output" if not sanitized_name else sanitized_name
# <<< [地端]
