import { useId } from "react";
import { Button, Form, Modal } from "react-bootstrap";

export function ConfirmDialog({
  show,
  message,
  onYes,
  onNo,
  onCancel,
  optionLabel,
  optionChecked,
  onOptionChange,
  okay,
}: {
  show: boolean;
  message: string;
  onYes: () => void;
  onNo: () => void;
  onCancel?: () => void;
  optionLabel?: string;
  optionChecked?: boolean;
  onOptionChange?: (checked: boolean) => void;
  okay?: boolean;
}) {
  const optionId = useId();
  return (
    <Modal show={show} onHide={onCancel || onNo} centered>
      <Modal.Body>
        <p className={optionLabel ? "mb-3" : "mb-0"}>{message}</p>
        {optionLabel && onOptionChange ? (
          <Form.Check
            type="checkbox"
            id={optionId}
            label={optionLabel}
            checked={Boolean(optionChecked)}
            onChange={(event) => onOptionChange(event.target.checked)}
          />
        ) : null}
      </Modal.Body>
      <Modal.Footer>
        {okay ? (
          <Button variant="primary" onClick={onYes}>
            Okay
          </Button>
        ) : (
          <>
            <Button variant="primary" onClick={onYes}>
              Yes
            </Button>
            <Button variant="outline-secondary" onClick={onNo}>
              No
            </Button>
            {onCancel ? (
              <Button variant="outline-secondary" onClick={onCancel}>
                Cancel
              </Button>
            ) : null}
          </>
        )}
      </Modal.Footer>
    </Modal>
  );
}
