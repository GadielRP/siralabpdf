import os
import shutil
import PyPDF2
import re
import time

def create_and_move_file(source_file_path, destination_directory, final_filename):
    """
    Creates the destination directory if it doesn't exist and moves the file into it,
    renaming it to final_filename during the move.
    """
    if not os.path.exists(destination_directory):
        os.makedirs(destination_directory, exist_ok=True)
        print(f"Created directory: {destination_directory}")
    
    destination_file_path = os.path.join(destination_directory, final_filename)

    retries = 0
    MAX_RETRIES = 5
    RETRY_DELAY = 1

    while retries < MAX_RETRIES:
        try:
            # Check if target file already exists in the destination folder
            if os.path.exists(destination_file_path) and source_file_path != destination_file_path:
                print(f"Skipping move for '{os.path.basename(source_file_path)}': '{final_filename}' already exists in '{destination_directory}'.")
                return False 
            
            shutil.move(source_file_path, destination_file_path)
            print(f"Moved '{os.path.basename(source_file_path)}' to '{destination_file_path}'")
            return True
        except OSError as e:
            if e.winerror == 32: # File in use
                retries += 1
                print(f"Retrying move for '{os.path.basename(source_file_path)}' ({retries}/{MAX_RETRIES}). File in use. Waiting {RETRY_DELAY}s...")
                time.sleep(RETRY_DELAY)
            else:
                print(f"An OS error occurred while moving {os.path.basename(source_file_path)}: {e}")
                return False
        except Exception as e:
            print(f"An unexpected error occurred during move for {os.path.basename(source_file_path)}: {e}")
            return False
    else:
        print(f"Failed to move '{os.path.basename(source_file_path)}' after {MAX_RETRIES} attempts due to file being in use.")
        return False


def rename_and_organize_pdfs(directory_path):
    MAX_RETRIES = 5
    RETRY_DELAY = 1

    for filename in os.listdir(directory_path):
        current_file_path = os.path.join(directory_path, filename)

        if os.path.isdir(current_file_path):
            continue

        if not filename.lower().endswith(".pdf"):
            print(f"Skipping '{filename}': Not a PDF file.")
            continue

        time.sleep(0.1) 

        is_acuse_file = "acuse" in filename.lower()
        is_analisis_file = "analisis" in filename.lower() and "acuse" not in filename.lower() 

        if is_acuse_file or is_analisis_file:
            try:
                with open(current_file_path, 'rb') as file:
                    reader = PyPDF2.PdfReader(file)
                    text_page_1 = ""
                    if len(reader.pages) > 0:
                        text_page_1 = reader.pages[0].extract_text()
                    else:
                        print(f"Warning: PDF '{filename}' has no pages. Skipping.")
                        continue
                
                # --- Uncomment this to see the full extracted text for debugging the company name ---
                # print(f"\n--- Extracted text from {filename} (Page 1) ---\n{text_page_1}\n--- End of text ---\n")

                determined_new_base_name = None
                determined_file_suffix = None
                determined_company_name = "Sin Empresa Definida" 

                company_name_match = None

                print(f"\nAttempting to find company name for: '{filename}'")

                if is_acuse_file:
                    # Acuses: Primary pattern: "usuario/contribuyente [NAME] , con RFC"
                    company_patterns_acuse = [
                        r"(?:usuario/contribuyente|El contribuyente)\s*(.+?)\s*,\s*con\s*RFC", # With comma before con RFC
                        r"(?:usuario/contribuyente|El contribuyente)\s*(.+?)\s+con\s*RFC", # Without comma
                        r"\|Nombre\s+Contribuyente:\s*(.+?)(?:\|\s*RFC|\s*\|Fecha|\s*\|Título\s+de\s+concesión|\|$)" # Cadena Original
                    ]
                    for i, pattern in enumerate(company_patterns_acuse):
                        company_name_match = re.search(pattern, text_page_1, re.IGNORECASE | re.DOTALL) # DOTALL for newlines
                        if company_name_match:
                            print(f"DEBUG (Acuse Pattern {i+1}): Matched raw company name: '{company_name_match.group(1).strip()}'")
                            break

                elif is_analisis_file:
                    company_patterns_analisis = [
                        # Analisis: PRIORITY 1 (CORREGIDO)
                        # Este patrón busca la línea "Análisis:", luego captura todo en la siguiente línea
                        # hasta un ":" y finalmente busca la línea "A continuación".
                        # Es robusto a caracteres especiales como 'Ó'.
                        r"Análisis:.*?\n\s*(.*?)\s*:\s*\nA\s+continuación",
                        
                        # Analisis: PRIORITY 2: "El contribuyente [NAME] con RFC" from legal disclaimer (if on page 1)
                        r"El contribuyente\s*(.+?)\s+con\s*RFC", 
                        
                        # Analisis: PRIORITY 3: Fallback to Cadena Original (if on page 1)
                        r"\|Nombre\s+Contribuyente:\s*(.+?)(?:\|\s*RFC|\s*\|Fecha|\s*\|Título\s+de\s+concesión|\|$)",
                        
                        # Analisis: PRIORITY 4 (LAST RESORT): General capitalized line ending in a colon.
                        r"^\s*([A-Z\s.,&'-]+?):" 
                    ]
                    for i, pattern in enumerate(company_patterns_analisis):
                        # Use re.MULTILINE for '^' and '$' and re.DOTALL for '.' across newlines
                        company_name_match = re.search(pattern, text_page_1, re.MULTILINE | re.IGNORECASE | re.DOTALL) 
                        if company_name_match:
                            print(f"DEBUG (Analisis Pattern {i+1}): Matched raw company name: '{company_name_match.group(1).strip()}'")
                            break
                            
                # --- Post-match processing and Sanitation ---
                if company_name_match:
                    raw_company_name = company_name_match.group(1).strip()
                    
                    # Replace all sequences of whitespace (including newlines) with a single space
                    cleaned_company_name = re.sub(r'\s+', ' ', raw_company_name).strip()
                    
                    determined_company_name = re.sub(r'\s*S\.A\.\s*de\s*C\.V\.', '', cleaned_company_name, flags=re.IGNORECASE).strip()
                    determined_company_name = re.sub(r'\s*S\.C\.', '', determined_company_name, flags=re.IGNORECASE).strip()
                    determined_company_name = re.sub(r'\s*A\.C\.', '', determined_company_name, flags=re.IGNORECASE).strip() 
                    determined_company_name = determined_company_name.replace(':', '').strip()
                    
                    # Filter invalid chars for folder names
                    determined_company_name = "".join(c for c in determined_company_name if c.isalnum() or c.isspace() or c in ['-', '_', '.', '&', '(', ')']).strip()
                    determined_company_name = determined_company_name.rstrip(',')
                    
                    # Final check for false positives after sanitation
                    if determined_company_name.lower() in ["folio conagua", "laboratorio", "nombre laboratorio", 
                                                        "nombre contribuyente", "conagua", "mercury lab",
                                                        "sistema de recepcion de analisis de laboratorio", "asunto"] or \
                    determined_company_name.lower().startswith('rfc'):
                        print(f"DEBUG: Sanitized name '{determined_company_name}' looks like a false positive. Resetting to default.")
                        determined_company_name = "Sin Empresa Definida"
                    
                    print(f"DEBUG: Final sanitized company name: '{determined_company_name}'")
                else: 
                    print(f"Warning: Could not find company name using any specific pattern in '{filename}'. Using default: '{determined_company_name}'.")

                # --- Extract Report Number and PD (unchanged, but ensure text_page_1 is used) ---
                if is_acuse_file:
                    report_info_match = re.search(r"laboratorio\s+número\s+(\S+)\s+PD/(\d+)", text_page_1, re.IGNORECASE)
                    if report_info_match:
                        full_report_numbers_str = report_info_match.group(1)
                        pd_number_str = report_info_match.group(2)
                        print(f"DEBUG (Acuse): Found in '{filename}' - Report numbers: {full_report_numbers_str}, PD: {pd_number_str}")
                        try:
                            pd_index = int(pd_number_str) - 1
                        except ValueError:
                            print(f"Warning: PD number '{pd_number_str}' is not a valid integer in '{filename}' (Acuse). Skipping file for renaming.")
                            continue
                        report_numbers_list = full_report_numbers_str.split('-')
                        if pd_index < len(report_numbers_list):
                            determined_new_base_name = report_numbers_list[pd_index]
                            determined_file_suffix = " AcuseFirmado.pdf"
                        else:
                            print(f"Could not find the report number at index {pd_index} in '{filename}' (Acuse). Skipping file for renaming.")
                    else:
                        print(f"Could not find 'laboratorio número XXXXX-YYYYY PD/Z' pattern in '{filename}' (Acuse). Skipping file for renaming.")
                        
                elif is_analisis_file:
                    pd_match = re.search(r"Análisis:\s*PD/?(\d*[A-Z]*)?", text_page_1, re.IGNORECASE)
                    report_numbers_match = re.search(r"Número de informe:\s*(\S+)", text_page_1, re.IGNORECASE)
                    
                    if pd_match and report_numbers_match:
                        pd_value_str = pd_match.group(1) if pd_match.group(1) else "1" 
                        full_report_numbers_str = report_numbers_match.group(1) 
                        
                        report_numbers_list = full_report_numbers_str.split('-')
                        determined_new_base_name = None

                        if pd_value_str.isdigit():
                            pd_index = int(pd_value_str) - 1
                            if pd_index < len(report_numbers_list):
                                determined_new_base_name = report_numbers_list[pd_index]
                        elif pd_value_str.isalpha() and len(report_numbers_list) >= 1: 
                            determined_new_base_name = report_numbers_list[0] 
                            print(f"DEBUG (Analisis): Found 'PDA'. Using first report number: '{determined_new_base_name}'.")
                        else:
                            print(f"Warning: Could not interpret PD value '{pd_value_str}' in '{filename}' (Analisis). Skipping file for renaming.")
                            continue

                        if determined_new_base_name:
                            determined_file_suffix = " AnalisisFirmado.pdf"
                        else:
                            print(f"Could not determine new base name from PD value or report numbers in '{filename}' (Analisis). Skipping file for renaming.")
                            continue
                    else:
                        print(f"Could not find 'PD/X' or 'Número de informe' in '{filename}' (Analisis). Skipping file for renaming.")

                # --- Rename and Organize Logic ---
                if determined_new_base_name and determined_file_suffix:
                    initial_new_filename = f"{determined_new_base_name}{determined_file_suffix}"
                    
                    temp_new_file_path_in_source_dir = os.path.join(directory_path, initial_new_filename)

                    final_file_name_for_move = initial_new_filename 

                    if current_file_path == temp_new_file_path_in_source_dir:
                        print(f"File '{filename}' is already correctly named. Proceeding to organize.")
                        final_file_name_for_move = filename 
                    else:
                        retries = 0
                        renamed_successfully_in_place = False
                        while retries < MAX_RETRIES:
                            try:
                                os.rename(current_file_path, temp_new_file_path_in_source_dir)
                                print(f"Renamed '{filename}' to '{initial_new_filename}'")
                                renamed_successfully_in_place = True
                                break 
                            except OSError as e:
                                if e.winerror == 32: 
                                    retries += 1
                                    print(f"Retrying rename for '{filename}' ({retries}/{MAX_RETRIES}). File in use. Waiting {RETRY_DELAY}s...")
                                    time.sleep(RETRY_DELAY)
                                else:
                                    print(f"An OS error occurred while renaming {filename}: {e}")
                                    break 
                            except Exception as e:
                                print(f"An unexpected error occurred during rename for {filename}: {e}")
                                break 
                        else: 
                            print(f"Failed to rename '{filename}' after {MAX_RETRIES} attempts due to file being in use. Skipping organization.")
                            continue
                        
                        if not renamed_successfully_in_place: 
                            continue

                    # --- Construct the folder name with Report Number + Company Name ---
                    if determined_company_name and determined_company_name != "Sin Empresa Definida":
                        folder_name_for_organization = f"{determined_new_base_name} {determined_company_name}"
                    else:
                        folder_name_for_organization = f"Reporte Sin Empresa ({determined_new_base_name})" 
                        print(f"Warning: Company name not fully determined for '{filename}'. Using folder name: '{folder_name_for_organization}'.")


                    # Now, move the (potentially renamed) file to its specific report/company folder
                    create_and_move_file(temp_new_file_path_in_source_dir, 
                                        os.path.join(directory_path, folder_name_for_organization), 
                                        final_file_name_for_move) 

                else:
                    print(f"Skipping '{filename}': Could not determine new name or file suffix. File remains in original location.")
            
            except FileNotFoundError:
                print(f"Error: File '{filename}' not found. It might have been moved or renamed by another process.")
            except PyPDF2.errors.PdfReadError:
                print(f"Error: Could not read PDF '{filename}'. It might be corrupted or encrypted.")
            except Exception as e:
                print(f"An unexpected error occurred while processing {filename}: {e}")
        else:
            print(f"Skipping '{filename}': Not an 'AcuseFirmado.pdf' or 'AnalisisFirmado.pdf' file type for processing.")
            

if __name__ == "__main__":
    rename_and_organize_pdfs(r"C:\Users\DELL\Downloads\NOBORRAR_to_rename")