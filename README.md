# Ghostwriter: Automated Test Generation Tool

## Overview

Ghostwriter is a production-ready automated test generation tool that creates comprehensive test files across your entire Python codebase. It uses AST parsing, coverage analysis, and intelligent templates to generate structured test files with proper imports, test classes, and parametrized tests.

## Key Features

- ✅ **Production Hardened**: Structured logging, error handling, security validation
- ✅ **Comprehensive Coverage**: Generate tests for entire codebase or specific directories
- ✅ **Smart Filtering**: Automatically excludes virtual environments and dependencies
- ✅ **Parallel Processing**: Optimized for large codebases with multiprocessing
- ✅ **Rich CLI**: Multiple subcommands with flexible options
- ✅ **Performance Monitoring**: Built-in metrics and timing analysis

## Installation & Setup

The tool is located at `scripts/automated_test_generation.py` and requires:

- Python 3.8+
- coverage.py
- psutil
- PyYAML

## CLI Usage

### Main Commands

```bash
# Show help
python scripts/automated_test_generation.py --help

# Analyze coverage and identify files needing tests
python scripts/automated_test_generation.py analyze

# Generate tests (main command)
python scripts/automated_test_generation.py generate [options]

# Run generated tests
python scripts/automated_test_generation.py run-tests

# Full pipeline: analyze → generate → run
python scripts/automated_test_generation.py pipeline
```

### Generate Command Options

#### Generate Tests for Specific Files

```bash
# Generate tests for specific files
python scripts/automated_test_generation.py generate --files src/core/config.py src/core/db.py

# Generate tests for all files in a directory
python scripts/automated_test_generation.py generate --directory src/core
```

#### Generate Tests for Entire Project

```bash
# Generate tests for ALL Python files (comprehensive coverage)
python scripts/automated_test_generation.py generate --all-files

# Dry run to see what would be generated
python scripts/automated_test_generation.py generate --all-files --dry-run
```

#### Advanced Options

```bash
# Verbose output with performance metrics
python scripts/automated_test_generation.py --verbose generate --all-files

# Custom output directory
python scripts/automated_test_generation.py generate --output-dir custom/tests --all-files

# Custom coverage threshold (default: 80%)
python scripts/automated_test_generation.py generate --threshold 90
```

## Generated Test Structure

Ghostwriter creates well-structured test files with:

### Test Classes

```python
class TestYourClass:
    def setup_method(self):
        """Set up test fixtures."""
        self.instance = YourClass()

    def test_initialization(self):
        """Test that class can be initialized."""
        assert self.instance is not None

    def test_basic_functionality(self):
        """Test basic functionality."""
        # TODO: Add specific test cases
        pass
```

### Standalone Function Tests

```python
def test_your_function():
    """Test the your_function function."""
    # TODO: Add specific test cases
    pass
```

### Parametrized Tests

```python
@pytest.mark.parametrize("input_val,expected", [
    (None, None),
    ("", ""),
    (0, 0),
    ([], []),
])
def test_edge_cases(input_val, expected):
    """Test edge cases with various inputs."""
    # TODO: Implement edge case testing
    pass
```

### Integration Tests

```python
def test_integration():
    """Integration test template."""
    # TODO: Add integration test logic
    pass
```

## Output Location

Generated tests are saved to:

- **Default**: `tests/ghostwriter/`
- **Custom**: Use `--output-dir` option

## Performance & Scaling

### Metrics

- **File Discovery**: ~0.01s for 698 files
- **Test Generation**: ~0.02s per file
- **Memory Usage**: Optimized streaming parsers
- **CPU Utilization**: Parallel processing support

### Filtering

Automatically excludes:

- Virtual environments (`.venv`, `venv`, `env`)
- Dependencies (`node_modules`, `site-packages`)
- Build artifacts (`__pycache__`, `*.pyc`)
- Common ignore patterns

## Examples

### Quick Start

```bash
# Generate tests for your entire codebase
python scripts/automated_test_generation.py generate --all-files

# Generate tests for core modules only
python scripts/automated_test_generation.py generate --directory src/core

# Test a specific file
python scripts/automated_test_generation.py generate --files src/core/multi_broker.py
```

### Enterprise Usage

```bash
# Full pipeline with verbose logging
python scripts/automated_test_generation.py --verbose pipeline

# Generate tests for low-coverage files only
python scripts/automated_test_generation.py generate --threshold 70

# Custom output for CI/CD integration
python scripts/automated_test_generation.py generate --output-dir tests/generated --all-files
```

## Best Practices

1. **Start Small**: Test with `--dry-run` first
2. **Review Generated Tests**: Add specific test logic to TODO sections
3. **Use Version Control**: Commit generated tests for tracking
4. **Regular Updates**: Re-run periodically to maintain coverage
5. **CI/CD Integration**: Add to your testing pipeline

## Troubleshooting

### Common Issues

- **No files found**: Check file paths and filtering rules
- **Import errors**: Ensure dependencies are installed
- **Permission errors**: Check write permissions for output directory

### Debug Mode

```bash
# Enable verbose logging
python scripts/automated_test_generation.py --verbose generate --all-files

# Check file discovery
python scripts/automated_test_generation.py generate --all-files --dry-run
```

## Integration with Existing Tests

Ghostwriter complements your existing test suite by:

- Generating missing test files
- Providing consistent structure
- Identifying untested code paths
- Maintaining test coverage metrics

The generated tests include TODO comments where you can add specific test logic based on your business requirements.
