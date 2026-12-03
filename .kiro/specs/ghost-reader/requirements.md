# Requirements Document

## Introduction

Ghost Reader is a reusable Python 3.12+ package (`ghost_reader/`), separate from the Revenant Ledger app. It reads a photo of any handwritten register page (shop khata, dairy milk book, school attendance, mosque donations) and returns structured rows. The register layout is described by a Register_Schema in YAML. A Gemini vision model does the reading, behind an interface so tests can use a fake reader. The default model is Gemini 2.5 Flash, and the model is configurable through the optional environment variable `GHOST_READER_MODEL`. Every cell carries a value, a confidence, and the bounding box of its line so the host app can crop the original handwriting. Output rows are always proposals that a human must confirm. Ghost Reader is also exposed as an MCP server (`ghost-reader-mcp`) packaged as a Kiro Power.

Note (not a requirement): in day-1 testing with the default model, amounts on Urdu-script pages were read correctly 57% of the time, versus 100% on Roman Urdu and English pages. This is why the model is configurable, and why unclear flagging, the arithmetic check, and mandatory human review matter most for Urdu-script pages.

## Glossary

- **Ghost_Reader**: The Python package `ghost_reader/` that turns a page image and a Register_Schema into Proposed_Rows.
- **Register_Schema**: A YAML document describing a register: its name, columns, column types, allowed enum values, optional Enum_Aliases per allowed enum value, optional written-total column, and language hints.
- **Enum_Alias**: A written word, declared in a Register_Schema for one allowed value of an `enum` column, that the Ghost_Reader maps to that allowed value (for example `credit` for `udhaar`). Each Enum_Alias is 1 to 64 characters long.
- **Enum_Match_Key**: The form of a text used for enum matching: the text with surrounding whitespace removed, then casefolded (Python `str.strip()` then `str.casefold()`).
- **Schema_Validator**: The component of Ghost_Reader that parses and validates a Register_Schema.
- **Column_Type**: One of `text`, `integer_money`, `date`, `enum`.
- **Language_Hint**: One of `urdu`, `roman_urdu`, `english`, declared in a Register_Schema.
- **Page_Reader**: The interface `PageReader` that takes a page image and a Register_Schema and returns raw cell readings.
- **Gemini_Reader**: The Page_Reader implementation that calls a Gemini vision model (default Gemini 2.5 Flash, configurable).
- **GHOST_READER_MODEL**: The optional environment variable that selects the Gemini model name used by the Gemini_Reader.
- **Model_Resolver**: The component that chooses the Gemini model name: explicit argument first, then `GHOST_READER_MODEL`, then the default model name; a blank or whitespace-only value at any level falls back to the next level.
- **Box_2D**: Gemini's native line location, a list `[y_min, x_min, y_max, x_max]` of four integers on a 0 to 1000 scale, normalised to page height for y and page width for x.
- **Box_Converter**: The component that converts a Box_2D into a Bounding_Box on the 0 to 1 scale, before the Bounding_Box is clamped and swapped.
- **Fake_Reader**: A Page_Reader implementation that returns canned readings for tests, with no network call.
- **Cell**: One value in a row, with `value`, `confidence`, and `unclear` flag.
- **Confidence**: One of `high`, `medium`, `low`.
- **Unclear**: A Cell state meaning the handwriting could not be read; its value is null.
- **Bounding_Box**: A rectangle `{x_min, y_min, x_max, y_max}` of floats in the closed range 0 to 1, normalised to page width and height, locating a row's line on the page.
- **Proposed_Row**: A row of Cells plus a Bounding_Box and a `status`.
- **Row_Status**: One of `proposed`, `confirmed`, `rejected`.
- **Paisa**: The integer money unit; 1 rupee equals 100 Paisa.
- **Money_Column**: A column of Column_Type `integer_money`.
- **Written_Total**: A total amount written on the page by the shopkeeper, read as an integer Paisa value.
- **Arithmetic_Checker**: The component that compares the sum of Money_Column values with the Written_Total.
- **Arithmetic_Flag**: A result record with `mismatch` boolean, `computed_total_paisa`, `written_total_paisa`, and `difference_paisa`.
- **Digit_Normaliser**: The single shared component that converts every Arabic-Indic digit (٠-٩, U+0660 to U+0669) and every Persian/Urdu digit (۰-۹, U+06F0 to U+06F9) in a text to the matching ASCII digit 0-9, digit by digit, and leaves all other characters unchanged. Used by both the Money_Text_Parser and the Date_Parser.
- **Money_Text_Parser**: The component that converts handwritten money text in rupees into an integer Paisa value.
- **Currency_Marker**: One of the affixes `Rs`, `Rs.`, `روپے` or `/-` that may surround a handwritten rupee amount.
- **Date_Parser**: The component that converts handwritten date text, including Urdu numerals and Urdu month names, into ISO 8601 dates.
- **Read_Result**: The Pydantic response of a page read: Proposed_Rows, optional Arithmetic_Flag, and warnings.
- **MCP_Server**: The `ghost-reader-mcp` Model Context Protocol server exposing Ghost_Reader tools.
- **Kiro_Power**: The installable package containing POWER.md and MCP server configuration for Kiro.
- **Bundled_Schema**: An example Register_Schema shipped with Ghost_Reader: `khata.yaml` and `milk_register.yaml`.

## Requirements

### Requirement 1: Register schema definition and validation

**User Story:** As a developer, I want to describe a register in YAML, so that Ghost_Reader can read any kind of handwritten register.

#### Acceptance Criteria

1. WHEN a YAML document of at most 100 KB is provided, THE Schema_Validator SHALL parse the document into a Pydantic Register_Schema model and return it with no validation errors.
2. THE Schema_Validator SHALL require each Register_Schema to declare between 1 and 50 columns, and SHALL require each column to declare a name of 1 to 64 characters and a Column_Type from `text`, `integer_money`, `date`, `enum`.
3. WHERE a column has Column_Type `enum`, THE Schema_Validator SHALL require a list of 1 to 100 allowed values, each 1 to 64 characters long and unique within that list.
4. THE Schema_Validator SHALL accept 0 to 3 Language_Hints from `urdu`, `roman_urdu`, `english` per Register_Schema, with no value repeated.
5. IF two columns in one Register_Schema share the same name (compared case-sensitively), THEN THE Schema_Validator SHALL reject the Register_Schema, name the duplicated column in the error, and produce no Register_Schema object.
6. IF a column declares a Column_Type outside `text`, `integer_money`, `date`, `enum`, THEN THE Schema_Validator SHALL reject the Register_Schema, name the column and the invalid type in the error, and produce no Register_Schema object.
7. IF the YAML document is malformed, THEN THE Schema_Validator SHALL return an error that includes the 1-based line number of the first syntax problem and SHALL produce no Register_Schema object.
8. IF a Register_Schema contains more than one validation error, THEN THE Schema_Validator SHALL return all of them in a single response, each with the path of the offending field, and SHALL produce no Register_Schema object.
9. FOR ALL valid Register_Schema objects, parsing the serialised YAML, then serialising, then parsing again SHALL produce a Register_Schema equal to the first parsed object (round-trip property), including Urdu-script column names and enum values.
10. THE Register_Schema SHALL provide a serialiser that writes a Register_Schema object to YAML that the Schema_Validator accepts without errors.
11. IF a YAML document is empty, larger than 100 KB, or its top level is not a mapping, THEN THE Schema_Validator SHALL reject it with an error stating which of these conditions applies and SHALL produce no Register_Schema object.
12. WHERE an enum column declares aliases, THE Schema_Validator SHALL accept the aliases only as a mapping from allowed values of that column to lists of Enum_Aliases, each 1 to 64 characters long, in which no two Enum_Aliases of the column (across all of its allowed values) share an Enum_Match_Key and no Enum_Alias shares an Enum_Match_Key with an allowed value other than the one it is declared for, and SHALL otherwise reject the Register_Schema with an error naming the column and the offending alias or key and produce no Register_Schema object.
13. IF a column whose Column_Type is not `enum` declares aliases, THEN THE Schema_Validator SHALL reject the Register_Schema with an error naming the column and SHALL produce no Register_Schema object.

### Requirement 2: Money columns store integer paisa

**User Story:** As a shopkeeper, I want amounts handled exactly, so that balances never drift because of rounding.

#### Acceptance Criteria

1. THE Ghost_Reader SHALL represent every Money_Column value as an integer number of Paisa, where 1 rupee equals 100 Paisa, within the range 0 to 999,999,999,999 Paisa inclusive.
2. IF a Money_Column value that is a floating-point number (including a whole-valued float such as 1250.0) is supplied to the Schema_Validator or to the Read_Result model, THEN THE Schema_Validator SHALL reject the value, return an error naming the column, and leave all previously stored values unchanged.
3. WHERE a Register_Schema declares a default or example value for a Money_Column, THE Schema_Validator SHALL accept only integer values and SHALL reject any other type with an error naming the column and the offending field.
4. WHEN handwritten money text is read, THE Money_Text_Parser SHALL first apply the Digit_Normaliser, so that ASCII digits (0-9), Arabic-Indic digits (٠-٩) and Persian/Urdu digits (۰-۹), alone or mixed within one text, are converted digit by digit to ASCII digits.
5. WHEN handwritten money text contains one or more Currency_Markers, THE Money_Text_Parser SHALL strip each Currency_Marker, matching `Rs` and `Rs.` without regard to letter case and ignoring whitespace around each marker, before converting the remaining text.
6. WHEN the text remaining after normalisation and stripping consists only of ASCII digits with optional thousands separators "," or "،", THE Money_Text_Parser SHALL treat the number as whole rupees and convert it to Paisa by integer multiplication by 100, without using floating-point arithmetic, so that "1250/-", "Rs 1250", "rs. 1,250/-", "۱۲۵۰ روپے", "١٢٥٠ روپے" and "1,250" each yield exactly 125000 Paisa.
7. IF the text remaining after normalisation and stripping is empty, contains no digit, or contains any character other than ASCII digits, "," and "،", THEN THE Money_Text_Parser SHALL mark the Cell as Unclear, set the Cell confidence to `low`, retain the original text in `raw_text`, and SHALL NOT substitute an estimated value.
8. IF the converted value exceeds 999,999,999,999 Paisa, THEN THE Money_Text_Parser SHALL mark the Cell as Unclear, set the Cell confidence to `low`, and SHALL NOT substitute an estimated value; because rupee text converts to a multiple of 100 Paisa, 9,999,999,999 rupees (999,999,999,900 Paisa) SHALL be accepted and 10,000,000,000 rupees SHALL be Unclear.
9. IF a Money_Column value is negative, THEN THE Ghost_Reader SHALL mark the Cell as Unclear, set the Cell confidence to `low`, and retain the original text for the user to review without storing a numeric value.

### Requirement 3: Page reader interface and Gemini implementation

**User Story:** As a developer, I want the vision model behind an interface, so that I can test everything without network calls.

#### Acceptance Criteria

1. THE Ghost_Reader SHALL define a Page_Reader interface with a method that accepts image bytes and a Register_Schema and returns raw cell readings, where each reading carries a value (or null) and a `confidence` of `high`, `medium` or `low`.
2. THE Gemini_Reader SHALL implement the Page_Reader interface using a Gemini vision model whose name the Model_Resolver selects: the explicit argument if it is not blank, else the value of `GHOST_READER_MODEL` if it is not blank, else the default model name `gemini-3.8-flash`.
3. THE Gemini_Reader SHALL read the API key from the environment variable `GEMINI_API_KEY` and SHALL NOT contain the key value in source code, logs, or error messages.
4. IF the environment variable `GEMINI_API_KEY` is missing, empty, or contains only whitespace, THEN THE Gemini_Reader SHALL raise a configuration error that names the variable, does not include any key value, and makes zero network calls.
5. THE Ghost_Reader SHALL provide a Fake_Reader that implements the Page_Reader interface and returns configured readings without a network call.
6. WHEN the Gemini_Reader sends a request, THE Gemini_Reader SHALL include the column names, Column_Types, allowed enum values, and Language_Hints from the Register_Schema in the prompt, and SHALL ask the model to report each row's location as a `box_2d` in the Box_2D native format.
7. THE Gemini_Reader SHALL instruct the model to return null for any value that cannot be read, and to avoid guessing, so that no value is invented.
8. WHEN the Gemini_Reader receives a model response, THE Gemini_Reader SHALL request a structured JSON response whose schema declares `box_2d` as the per-row location in the Box_2D native format, and validate it with a Pydantic model before returning any reading.
9. IF the model response is not valid JSON or fails Pydantic validation, THEN THE Gemini_Reader SHALL raise a read error that includes the validation failure details and returns zero rows (no partial rows).
10. IF the Gemini API call fails or does not complete within 60 seconds, THEN THE Gemini_Reader SHALL raise a read error whose failure kind is exactly one of timeout, rate limit, authentication, network, busy, or model unavailable, with no retry and no partial rows.
11. THE Ghost_Reader SHALL send page images only to the Gemini API and to no other third-party endpoint.
12. THE `.env.example` file SHALL list `GEMINI_API_KEY` by name with no value, and SHALL list `GHOST_READER_MODEL` by name with no value as an optional variable.
13. IF an explicit model argument or `GHOST_READER_MODEL` is unset, empty, or only whitespace, THEN THE Model_Resolver SHALL skip that level and use the next level.
14. THE Ghost_Reader SHALL define the default model name in exactly one place in the source tree, and every other source file SHALL reference that definition.
15. THE Read_Result SHALL record the model name used for the read in an optional `model` field, containing the name only and never an API key.
16. WHEN the Gemini_Reader sends a request, THE Gemini_Reader SHALL also include in the prompt the Register_Schema description and, for each allowed enum value, its declared Enum_Aliases, and SHALL still ask the model to return each enum text exactly as written on the page, so that the mapping from written text to allowed value is done by the Ghost_Reader (Requirement 5, criterion 9) and not by the model. This criterion extends criterion 6.

### Requirement 4: Image input handling

**User Story:** As a shopkeeper, I want to photograph a page with my phone, so that I do not need a scanner.

#### Acceptance Criteria

1. WHEN image bytes in JPEG, PNG, or WebP format with a size of 1 byte to 10 MB (10,485,760 bytes) inclusive are provided, THE Ghost_Reader SHALL accept the image for reading.
2. IF the image bytes are empty, THEN THE Ghost_Reader SHALL reject the image, send nothing to the Page_Reader, save no entries, and return an error indicating that the image is empty and listing JPEG, PNG, and WebP as the supported formats.
3. IF the image bytes are non-empty and the content is not a JPEG, PNG, or WebP image, as determined by the image content rather than by file name or declared type, THEN THE Ghost_Reader SHALL reject the image, send nothing to the Page_Reader, save no entries, and return an error listing JPEG, PNG, and WebP as the supported formats.
4. IF the image size exceeds 10 MB (10,485,760 bytes), THEN THE Ghost_Reader SHALL reject the image, send nothing to the Page_Reader, save no entries, and return an error indicating the 10 MB limit.
5. WHEN a JPEG image carries an EXIF orientation tag with a value of 2 to 8, THE Ghost_Reader SHALL transform the image pixels to the upright orientation before sending the image to the Page_Reader.
6. IF a JPEG image has no EXIF orientation tag, or the tag value is 1 or outside the range 1 to 8, THEN THE Ghost_Reader SHALL send the image to the Page_Reader without changing its orientation.
7. IF the image content is a supported format but cannot be decoded (for example, truncated or corrupt data), THEN THE Ghost_Reader SHALL reject the image, send nothing to the Page_Reader, save no entries, and return an error indicating that the image could not be read and asking the user to retake the photo.

### Requirement 5: Cell value, confidence, and unclear marking

**User Story:** As a shopkeeper, I want to know which values the machine is unsure about, so that I check those first.

#### Acceptance Criteria

1. WHEN the Ghost_Reader returns a Cell, THE Ghost_Reader SHALL include in that Cell a value, a Confidence, and an Unclear flag.
2. THE Ghost_Reader SHALL set the Confidence of every Cell to exactly one of `high`, `medium`, `low`.
3. IF a Page_Reader returns a null value for a Cell, THEN THE Ghost_Reader SHALL set the Unclear flag to true, set the value to null, and set the Confidence to `low`.
4. IF a Page_Reader returns an enum value outside the allowed values of the column, THEN THE Ghost_Reader SHALL set the Unclear flag to true, set the value to null, and set the Confidence to `low`.
5. IF a Page_Reader returns a Confidence that is missing or is not exactly one of `high`, `medium`, `low` (case-sensitive) for a Cell, THEN THE Ghost_Reader SHALL set the Confidence of that Cell to `low` and SHALL leave the Unclear flag and value unchanged.
6. IF a Page_Reader returns a date text that the Date_Parser cannot convert to an ISO 8601 date (`YYYY-MM-DD`), THEN THE Ghost_Reader SHALL set the Unclear flag to true, set the value to null, and set the Confidence to `low`.
7. WHEN the Ghost_Reader returns a Cell with the Unclear flag set to true, THE Ghost_Reader SHALL include in that Cell a `raw_text` field containing the exact text the Page_Reader returned for that Cell, or null if the Page_Reader returned no text.
8. IF the Page_Reader returns no reading for a Cell, THEN THE Ghost_Reader SHALL set the value to null, set the Unclear flag to true, set the Confidence to `low`, and SHALL NOT fill any default value.
9. WHEN a Page_Reader returns an enum text whose Enum_Match_Key equals the Enum_Match_Key of an allowed value of the column or of one of that value's declared Enum_Aliases, THE Ghost_Reader SHALL set the value to that allowed value, keep the Confidence the Page_Reader returned (subject to criterion 5), and set `raw_text` to the text exactly as the Page_Reader returned it. Any other enum text stays Unclear, null and `low` under criterion 4. This criterion refines criterion 4.

### Requirement 6: Date parsing

**User Story:** As a shopkeeper who writes dates in Urdu, I want my dates understood, so that entries sort correctly.

#### Acceptance Criteria

1. WHEN a date text contains Arabic-Indic digits (٠-٩, U+0660 to U+0669) or Persian/Urdu digits (۰-۹, U+06F0 to U+06F9), THE Date_Parser SHALL apply the same Digit_Normaliser used by the Money_Text_Parser before parsing, converting Arabic-Indic ٠→0 through ٩→9 and Persian/Urdu ۰→0 through ۹→9, and converting mixed-script input digit by digit, so that a date text written in either digit set, or a mix of both with ASCII digits, produces the same result as the same digits in ASCII.
2. WHEN a date text contains an Urdu month name such as نومبر, THE Date_Parser SHALL map the month name to its month number from 1 to 12.
3. WHEN a date text contains a Roman Urdu or English month name, THE Date_Parser SHALL map the month name to its month number from 1 to 12, matching full names and three-letter abbreviations without regard to letter case.
4. WHEN a date text resolves to a valid calendar date, THE Date_Parser SHALL return the date in ISO 8601 format `YYYY-MM-DD` with a four-digit year, a two-digit month and a two-digit day.
5. IF a date text has no year AND the read request supplies a year, THEN THE Date_Parser SHALL use the year supplied in the read request.
6. IF a date text has no year AND the read request supplies no year, THEN THE Date_Parser SHALL return Unclear and SHALL NOT assume a year.
7. IF a date text resolves to an invalid calendar date (for example 31 November or 29 February in a non-leap year), THEN THE Date_Parser SHALL return Unclear and SHALL NOT adjust the day, month or year to a nearby valid date.
8. IF a date text is empty, contains no recognisable day, month name or numeric month, or has a month name that matches no known Urdu, Roman Urdu or English name, THEN THE Date_Parser SHALL return Unclear and SHALL NOT raise an unhandled error.
9. THE Date_Parser SHALL provide a formatter that writes a date as ISO 8601 text in the form `YYYY-MM-DD`.
10. FOR ALL valid dates with a year from 1900 to 2100, formatting then parsing the date SHALL produce the original date (round-trip property).
11. WHEN a date text has the form D/M/YY or D-M-YY (one or two digits for day and month, the same separator twice, and a two-digit year), THE Date_Parser SHALL read the year as 2000 + YY. Any other two-digit year SHALL return Unclear. An invalid calendar date in this form (for example 31/2/26) SHALL return Unclear (criterion 7).

### Requirement 7: Bounding boxes per line

**User Story:** As a developer, I want the location of each line on the page, so that the app can crop the original handwriting next to the typed value.

#### Acceptance Criteria

1. WHEN a page has been read, THE Ghost_Reader SHALL return exactly one Bounding_Box for every Proposed_Row, with four coordinates named x_min, y_min, x_max and y_max.
2. THE Ghost_Reader SHALL express every Bounding_Box coordinate as a float from 0 to 1 inclusive, normalised to the page width for x and to the page height for y.
3. THE Ghost_Reader SHALL ensure x_min is less than or equal to x_max and y_min is less than or equal to y_max for every Bounding_Box it returns.
4. IF a Page_Reader returns a Bounding_Box coordinate below 0 or above 1, THEN THE Ghost_Reader SHALL clamp that coordinate to 0 when it is below 0, or to 1 when it is above 1, and SHALL keep the other coordinates unchanged.
5. IF a Page_Reader returns a Bounding_Box with x_min greater than x_max or y_min greater than y_max, THEN THE Ghost_Reader SHALL swap the values of each offending pair so the returned values satisfy criterion 3.
6. IF a Page_Reader returns no Bounding_Box for a row, or returns a Bounding_Box with fewer than four coordinates, THEN THE Ghost_Reader SHALL set the row's Bounding_Box to the full page `{x_min: 0, y_min: 0, x_max: 1, y_max: 1}` and SHALL add one warning to that row indicating the line location is unknown, while keeping all other fields of the row unchanged.
7. IF a Page_Reader returns a Bounding_Box coordinate that is not a finite number (NaN, positive or negative infinity, null, or a non-numeric value), THEN THE Ghost_Reader SHALL treat the Bounding_Box as missing and apply criterion 6.
8. WHEN rows are returned, THE Ghost_Reader SHALL order the rows by y_min ascending, using the original Page_Reader order to break ties, and the order SHALL be computed after clamping, swapping and full-page substitution have been applied.
9. WHEN a Page_Reader returns a Box_2D `[y_min, x_min, y_max, x_max]` of four finite numbers, THE Box_Converter SHALL divide each value by 1000 and reorder the values to x_min, y_min, x_max, y_max, before the clamping of criterion 4 and the swapping of criterion 5 are applied.
10. IF a Box_2D is not a list or tuple of exactly four finite numbers, none of which is a boolean, THEN THE Box_Converter SHALL treat the Bounding_Box as missing and criterion 6 SHALL apply.
11. WHEN a Box_2D value is below 0 or above 1000, THE Box_Converter SHALL convert it without change of range, so that criterion 4 clamps the resulting coordinate to 0 or 1.

### Requirement 8: Human confirmation, rows always proposed

**User Story:** As a shopkeeper, I want to review every line before it counts, so that nothing wrong is saved silently.

#### Acceptance Criteria

1. WHEN the Ghost_Reader returns the result of a page read, THE Ghost_Reader SHALL set the Row_Status of every Proposed_Row in the result to `proposed`, including when the result contains zero rows.
2. THE Ghost_Reader SHALL provide no operation that returns a row with Row_Status `confirmed` or `rejected` from a page read.
3. IF a Page_Reader response carries a status value on a row, THEN THE Ghost_Reader SHALL discard the supplied status value, set the Row_Status of that row to `proposed`, and continue processing the remaining rows of the response.
4. WHEN a caller submits a human decision of `confirm` or `reject` for a Proposed_Row whose Row_Status is `proposed`, THE Ghost_Reader SHALL return a new row with Row_Status `confirmed` or `rejected` respectively, containing the Cell values supplied by the caller, and SHALL leave the original Proposed_Row unchanged.
5. IF a caller submits a human decision for a row whose Row_Status is not `proposed`, THEN THE Ghost_Reader SHALL reject the decision with an error indicating that the row has already been decided, and SHALL return no new row.
6. IF a caller submits a `confirm` decision in which a Cell value is `unclear`, missing, or fails validation for its field type, THEN THE Ghost_Reader SHALL reject the decision with an error identifying each offending field, and SHALL return no confirmed row.
7. THE Ghost_Reader SHALL leave persistence of confirmed rows to the host application, and SHALL perform zero database writes during a page read or a human decision.

### Requirement 9: Arithmetic check against the written total

**User Story:** As a shopkeeper, I want a warning when the page total does not match its lines, so that I catch misread amounts.

#### Acceptance Criteria

1. WHERE a Register_Schema has at least one Money_Column, WHILE the page has a readable Written_Total, THE Arithmetic_Checker SHALL compute the sum, in integer Paisa, of the values of the designated Money_Column across all rows whose Money_Column Cell is not Unclear.
2. WHEN the computed sum differs from the Written_Total, THE Arithmetic_Checker SHALL return an Arithmetic_Flag with `mismatch` true and `difference_paisa` equal to the Written_Total minus the computed sum, as a signed integer Paisa value that is negative when the computed sum exceeds the Written_Total.
3. WHEN the computed sum equals the Written_Total, THE Arithmetic_Checker SHALL return an Arithmetic_Flag with `mismatch` false and `difference_paisa` equal to 0.
4. THE Arithmetic_Checker SHALL set `mismatch` to true if and only if the computed sum is not equal to the Written_Total.
5. THE Arithmetic_Checker SHALL perform the sum and comparison using integer Paisa arithmetic only, with no floating-point values at any step.
6. IF the Written_Total is unreadable or marked Unclear, THEN THE Arithmetic_Checker SHALL return no Arithmetic_Flag, add one warning to the page result stating the total was not read, and leave all row values unchanged.
7. IF one or more rows have an Unclear Money_Column Cell, THEN THE Arithmetic_Checker SHALL include in the Arithmetic_Flag `excluded_row_count` equal to the number of those rows, and SHALL set it to 0 when no rows are excluded.
8. WHERE a Register_Schema has no Money_Column, THE Arithmetic_Checker SHALL return no Arithmetic_Flag and add no warning.
9. WHERE a Register_Schema has more than one Money_Column, THE Register_Schema SHALL designate exactly one column as the total column through a `total_of` setting, and IF `total_of` is missing or names a column that is not a Money_Column in that Register_Schema, THEN THE Schema_Validator SHALL reject the Register_Schema with an error identifying the `total_of` setting and SHALL NOT save or activate the Register_Schema.
10. THE Arithmetic_Checker SHALL leave all row values unchanged and apply no adjustment, balancing entry, or correction to any amount, including when `mismatch` is true.

### Requirement 10: Read result contract

**User Story:** As a developer, I want a single typed response, so that I can build any register app on top of Ghost_Reader.

#### Acceptance Criteria

1. WHEN a page read completes successfully, THE Ghost_Reader SHALL return exactly one Pydantic Read_Result model.
2. THE Read_Result SHALL contain the schema name (a non-empty string of 1 to 100 characters), a list of Proposed_Rows (0 to 200 items), an Arithmetic_Flag that is either present or null, an optional `model` field (null, or the model name as a string of 1 to 100 characters), and a list of warnings (0 to 50 items, each a string of 1 to 300 characters).
3. IF a page contains no readable rows, THEN THE Ghost_Reader SHALL return a Read_Result with an empty row list and at least one warning indicating that no rows were found, and SHALL NOT invent any row.
4. FOR ALL valid Read_Result values, THE Ghost_Reader SHALL serialise the Read_Result to JSON and deserialise that JSON to a Read_Result equal to the original in every field, including unclear markers, per-field confidence values (high, medium or low), and integer paisa amounts.
5. THE Ghost_Reader SHALL assign each Proposed_Row in a Read_Result a line number that is a 1-based integer, starts at 1, increases by exactly 1 per row, and follows the top-to-bottom order of rows on the page.
6. IF the page read fails (for example, the vision model call fails or its output cannot be parsed into a Read_Result), THEN THE Ghost_Reader SHALL return an error indicating the failure reason, SHALL NOT return a partial Read_Result, and SHALL NOT save any data.

### Requirement 11: Bundled example schemas

**User Story:** As a new user, I want working example schemas, so that I can read a khata or milk register on day one.

#### Acceptance Criteria

1. THE Ghost_Reader SHALL ship a Bundled_Schema named `khata.yaml` with exactly five columns: date, customer name, item, amount, and entry type.
2. THE Bundled_Schema `khata.yaml` SHALL declare the entry type column as an `enum` with exactly two allowed values: `udhaar` and `jama`.
3. THE Bundled_Schema `khata.yaml` SHALL declare the amount column as `integer_money` (integer paisa, no fractional or floating-point values) and the date column as `date` (ISO 8601 `YYYY-MM-DD`).
4. THE Ghost_Reader SHALL ship a Bundled_Schema named `milk_register.yaml` with exactly four columns: date, customer name, quantity in litres, and amount.
5. THE Bundled_Schema `milk_register.yaml` SHALL declare the amount column as `integer_money` and the date column as `date`.
6. THE Bundled_Schema `khata.yaml` and `milk_register.yaml` SHALL each declare the Language_Hints `urdu`, `roman_urdu`, and `english`.
7. WHEN the Schema_Validator validates each Bundled_Schema, THE Schema_Validator SHALL report zero errors for both `khata.yaml` and `milk_register.yaml`.
8. WHEN the list-Bundled_Schemas operation is invoked, THE Ghost_Reader SHALL return one item per Bundled_Schema (2 items), each containing its name and a non-empty description of at most 200 characters.
9. IF a Bundled_Schema file is missing or fails Schema_Validator validation when the list-Bundled_Schemas operation is invoked, THEN THE Ghost_Reader SHALL omit that schema from the list, return an error indication that names the affected schema, and still return the remaining valid Bundled_Schemas.
10. THE Bundled_Schema `khata.yaml` SHALL declare on the entry type column exactly these Enum_Aliases: for `udhaar`: `udhaar`, `udhar`, `baqi`, `baaki`, `qarz`, `credit`, `due`, `ادھار`; for `jama`: `jama`, `wusool`, `wasool`, `mila`, `ada`, `paid`, `payment`, `received`, `cash`, `جمع`. This criterion extends criterion 2.
11. IF a Page_Reader returns the entry type text `diya` (in any letter case, with or without surrounding whitespace) for a `khata.yaml` read, THEN THE Ghost_Reader SHALL mark the entry type Cell Unclear with a null value and Confidence `low`, because `diya` ("gave") is ambiguous between credit given and payment and is deliberately declared as an Enum_Alias of neither `udhaar` nor `jama`.

### Requirement 12: MCP server tools

**User Story:** As a Kiro user, I want Ghost Reader as MCP tools, so that I can read register pages from my agent.

#### Acceptance Criteria

1. THE MCP_Server SHALL be named `ghost-reader-mcp` and SHALL expose exactly three tools: `read_page`, `list_schemas`, and `validate_schema`.
2. WHEN `read_page` is called with exactly one image source (an image path or a base64-encoded image of at most 10 MB decoded) and exactly one schema source (a Bundled_Schema name or inline schema YAML of at most 100 KB), THE MCP_Server SHALL return a Read_Result as JSON containing a `confidence` value of `high`, `medium` or `low` for every extracted field.
3. WHEN `list_schemas` is called, THE MCP_Server SHALL return the name and description of every Bundled_Schema, with zero entries returned as an empty list.
4. WHEN `validate_schema` is called with schema YAML, THE MCP_Server SHALL return a result with `valid` set to true or false and a list of validation errors, each error containing the field path and a description of the problem, where the list is empty if `valid` is true.
5. THE MCP_Server SHALL define a Pydantic model for the input and for the output of every tool.
6. IF `read_page` references a schema name that does not exist, THEN THE MCP_Server SHALL return an error listing all available Bundled_Schema names and SHALL NOT call the Gemini API.
7. IF `read_page` references an image path that does not exist or cannot be read, THEN THE MCP_Server SHALL return an error naming the path and SHALL NOT call the Gemini API.
8. IF `read_page` is called with both or neither of the image sources, or with both or neither of the schema sources, or with a base64 image that cannot be decoded, or with inline schema YAML that fails validation, THEN THE MCP_Server SHALL return an error identifying the invalid input and SHALL NOT call the Gemini API.
9. IF a tool raises an unexpected exception, THEN THE MCP_Server SHALL return a structured error containing an error type and a message, and the error text SHALL NOT contain the value of `GEMINI_API_KEY`.
10. THE MCP_Server SHALL return every row from `read_page` with Row_Status `proposed`.
11. WHEN the MCP_Server process is launched, THE MCP_Server SHALL accept requests over the stdio transport and SHALL be ready to list its tools within 5 seconds, whether or not `GEMINI_API_KEY` is set.
12. IF `GEMINI_API_KEY` is not set when `read_page` is called, THEN THE MCP_Server SHALL return an error stating that the key is missing, without including any key value.

### Requirement 13: Kiro Power packaging

**User Story:** As a Kiro user, I want to install Ghost Reader as a Power, so that I can use it without manual setup.

#### Acceptance Criteria

1. THE Kiro_Power SHALL contain a `POWER.md` file that includes a name, a description of at most 300 characters, at least 3 keywords, and usage instructions for each of the three Ghost Reader tools.
2. THE Kiro_Power SHALL contain an MCP server configuration that starts `ghost-reader-mcp` as a local process communicating over stdio.
3. THE Kiro_Power SHALL name `GEMINI_API_KEY` as a required environment variable and `GHOST_READER_MODEL` as an optional environment variable in `POWER.md` and in the MCP server configuration, and neither file SHALL contain a value for either variable other than an environment placeholder.
4. THE `POWER.md` file SHALL state that every row returned by Ghost Reader has the status `proposed` and requires explicit human confirmation before it is saved.
5. THE `POWER.md` file SHALL include exactly one worked example of reading a khata page with the `khata.yaml` schema, showing the input (a ledger page photo) and the resulting rows, each with a `confidence` of `high`, `medium` or `low` per field.
6. THE Kiro_Power SHALL declare `ghost-reader-mcp` as a console script entry point of the Python package, so that running `ghost-reader-mcp` from a shell after package installation starts the MCP server.
7. THE repository SHALL contain no value of `GEMINI_API_KEY` in any committed file, and `.env.example` SHALL list the names `GEMINI_API_KEY` and `GHOST_READER_MODEL` only, with no values.
8. IF `GEMINI_API_KEY` is not set when `ghost-reader-mcp` starts, THEN THE MCP_Server SHALL still start and write a warning to stderr naming `GEMINI_API_KEY` as the missing variable, without printing any key value, so that `list_schemas` and `validate_schema` remain usable.

### Requirement 14: Package independence

**User Story:** As a developer, I want Ghost Reader to stand alone, so that other projects can reuse it.

#### Acceptance Criteria

1. THE Ghost_Reader SHALL contain zero import statements, in any source or test file, that reference a module in the Revenant Ledger application package, so that a static scan of all Ghost_Reader files finds 0 such imports.
2. THE Ghost_Reader SHALL have its own `pyproject.toml` that lists every runtime dependency and lists pytest and Hypothesis as test dependencies, each with a pinned or bounded version.
3. WHEN Ghost_Reader is installed from its own `pyproject.toml` into a clean Python 3.12+ environment (tested on 3.14) that does not contain the Revenant Ledger application package, THE Ghost_Reader SHALL import successfully and its test suite SHALL complete with 0 collection errors.
4. THE Ghost_Reader SHALL define every request type and every response type as a Pydantic model, including a `confidence` field with the values `high`, `medium` or `low` for each extracted field in the response.
5. WHILE `GEMINI_API_KEY` is unset and the network is unavailable, THE Ghost_Reader test suite SHALL run to completion using the Fake_Reader and make 0 outbound network connections.
6. IF a Ghost_Reader test attempts an outbound network connection while the Fake_Reader is in use, THEN THE Ghost_Reader test suite SHALL fail that test with an error identifying the attempted connection.

### Requirement 15: Property-based test coverage

**User Story:** As a maintainer, I want property tests on the core invariants, so that regressions in money, boxes, and totals are caught early.

#### Acceptance Criteria

1. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL Python float values (including NaN, positive infinity, negative infinity, negative zero, and integral-valued floats such as 5.0) supplied for a Money_Column, THE Schema_Validator SHALL reject the value and report a validation error that identifies the Money_Column.
2. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL Bounding_Boxes returned by a Fake_Reader with arbitrary finite and non-finite (NaN, positive infinity, negative infinity) coordinates, every Bounding_Box in the Read_Result has each coordinate greater than or equal to 0 and less than or equal to 1, with x_min less than or equal to x_max and y_min less than or equal to y_max.
3. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL lists of 0 to 100 integer Paisa amounts and any integer Written_Total, THE Arithmetic_Checker SHALL set `mismatch` to true if and only if the sum of the amounts is not equal to the Written_Total.
4. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL Fake_Reader outputs containing 0 to 100 rows, every row in the Read_Result has Row_Status `proposed`.
5. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL valid Register_Schema instances, serialising to YAML and parsing the result yields a Register_Schema equal to the original, as specified in Requirement 1.
6. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL valid dates, formatting the date as ISO 8601 (`YYYY-MM-DD`) and parsing the result yields the original date, and that rewriting the digits of the formatted text in ASCII, Arabic-Indic, Persian/Urdu or a per-digit mix of these sets yields the same parsed date, as specified in Requirement 6.
7. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL valid Read_Result instances, serialising to JSON and parsing the result yields a Read_Result equal to the original, as specified in Requirement 10.
8. THE Ghost_Reader test suite SHALL run each Hypothesis property test with a minimum of 100 generated examples and complete the full set of property tests within 120 seconds.
9. IF a Hypothesis property test finds a counterexample, THEN THE Ghost_Reader test suite SHALL fail that test and report the minimal failing input.
10. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL integer rupee amounts from 0 to 9,999,999,999, any per-digit choice of ASCII, Arabic-Indic or Persian/Urdu digits, and any combination of Currency_Markers (`Rs`, `rs.`, `RS`, `روپے`, `/-`) with surrounding whitespace, THE Money_Text_Parser SHALL return exactly the rupee amount multiplied by 100 as an integer Paisa value, as specified in Requirement 2.
11. THE Ghost_Reader test suite SHALL include unit tests asserting that the Box_Converter maps `[100, 200, 300, 400]` to x_min 0.2, y_min 0.1, x_max 0.4, y_max 0.3, maps `[0, 0, 1000, 1000]` to the full page, and treats malformed Box_2D values (wrong length, null, string, NaN, infinity, boolean) as missing.
12. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL four integers from 0 to 1000 given as `[y_min, x_min, y_max, x_max]`, THE Box_Converter SHALL return x_min, y_min, x_max and y_max equal to the matching input divided by 1000, correctly reordered, with every coordinate within 0 to 1.
13. THE Ghost_Reader test suite SHALL include a Hypothesis property test asserting that, FOR ALL combinations of explicit argument and `GHOST_READER_MODEL` value (each unset, empty, whitespace-only, or a name), THE Model_Resolver SHALL return the explicit argument if not blank, else the environment value if not blank, else the default model name, and the result SHALL never be blank.
14. THE Ghost_Reader test suite SHALL include a test asserting that the default model name literal appears exactly once in the source tree of the package.
