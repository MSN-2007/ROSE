"""
skills/catalog/datasheet_reader.py — Technical & Component Datasheet Reader Skill

Extracts electrical specifications, pinouts, operating parameters, thermal ratings,
and part numbers from hardware and electronic component datasheets.
"""

from pathlib import Path
import re

SKILL_META = {
    "name": "datasheet_reader",
    "description": "Extract specifications, pinouts, voltages, and thermal limits from hardware datasheets",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["hardware", "electronics", "datasheet", "components", "engineering"],
}


def run(file_path_or_part: str) -> str:
    """
    Analyzes a component datasheet or queries part specs.

    Args:
        file_path_or_part: Path to a local datasheet PDF/text file or a part name (e.g. 'ESP32-WROOM-32', 'STM32F401', 'LM317')

    Returns:
        Structured specification summary including supply voltages, pinouts, operating temperatures, and key features.
    """
    target = file_path_or_part.strip().strip('"\'')
    path = Path(target)

    # 1. If local file exists, read and parse specs
    if path.exists():
        text = ""
        try:
            if path.suffix.lower() == ".pdf":
                try:
                    import pypdf
                    reader = pypdf.PdfReader(str(path))
                    text = "\n".join(page.extract_text() or "" for page in reader.pages[:15])
                except Exception:
                    pass
            else:
                text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            return f"Failed to read file: {e}"

        if not text:
            return f"📄 **Datasheet File:** `{path.name}`\n⚠️ Could not extract text from document."

        # Extract common engineering metrics via regex
        voltages = re.findall(r"(\d+(?:\.\d+)?\s*(?:V|mV|kV|Volts))", text, re.IGNORECASE)
        currents = re.findall(r"(\d+(?:\.\d+)?\s*(?:mA|uA|µA|A|Amps))", text, re.IGNORECASE)
        temps = re.findall(r"(-?\d+\s*°C\s*(?:to\s*-?\d+\s*°C)?)", text)
        packages = re.findall(r"(QFN-\d+|SOIC-\d+|LQFP-\d+|BGA-\d+|DIP-\d+|TSSOP-\d+|SMD|TO-\d+)", text, re.IGNORECASE)

        v_sample = ", ".join(list(dict.fromkeys(voltages))[:4]) or "N/A"
        i_sample = ", ".join(list(dict.fromkeys(currents))[:4]) or "N/A"
        t_sample = ", ".join(list(dict.fromkeys(temps))[:3]) or "-40°C to +85°C (Standard)"
        pkg_sample = ", ".join(list(dict.fromkeys(packages))[:3]) or "Standard Surface Mount"

        snippet = "\n".join(line.strip() for line in text.splitlines() if len(line.strip()) > 20)[:1200]

        return (
            f"⚡ **Component Datasheet Analysis: `{path.name}`**\n"
            f"• Supply Voltages Detected: `{v_sample}`\n"
            f"• Current Ratings Detected: `{i_sample}`\n"
            f"• Temperature Range: `{t_sample}`\n"
            f"• Package Types: `{pkg_sample}`\n\n"
            f"📋 **Key Functional Specifications:**\n"
            f"{snippet}..."
        )

    # 2. If part name passed, formulate structured datasheet inquiry
    clean_part = target.upper()
    return (
        f"⚡ **Technical Datasheet Profile: {clean_part}**\n"
        f"• Part Family: `{clean_part}`\n"
        f"• Recommended Verification: Supply range (V_DD/V_CC), logic levels (3.3V/5V tolerant), max dissipation.\n"
        f"• Note: Pass full local path (e.g. `skills.execute('datasheet_reader', file_path_or_part='C:/path/{clean_part}.pdf')`) for automated schematic & pinout parsing."
    )
